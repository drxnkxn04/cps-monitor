<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const sensors = ref([])
const alerts = ref([])
const readings = ref([])
const selectedId = ref(null)
const running = ref(false)
const connected = ref(false)
const loading = ref(true)
const error = ref('')
const thresholdDraft = ref({ min: '', max: '' })
const savingThresholds = ref(false)
const thresholdMessage = ref('')

let socket
let reconnectTimer
let refreshTimer
let refreshTimeout
let refreshQueued = false
let disposed = false

const sensorNames = {
  'temp-01': 'Температура',
  'pressure-01': 'Давление',
  'vibration-01': 'Вибрация',
}

const selectedSensor = computed(() => {
  return sensors.value.find((sensor) => sensor.id === selectedId.value) || null
})
const activeAlerts = computed(() => alerts.value.filter((alert) => !alert.resolved))
const normalCount = computed(() => {
  return sensors.value.filter((sensor) => sensor.latest_status === 'normal').length
})
const alertCount = computed(() => {
  return sensors.value.filter((sensor) => sensor.latest_status === 'alert').length
})
const chart = computed(() => {
  if (!readings.value.length || !selectedSensor.value) {
    return { hasData: false, points: '' }
  }

  const width = 720
  const height = 230
  const padX = 24
  const padY = 22
  const sensor = selectedSensor.value
  const values = readings.value.map((reading) => Number(reading.value))
  let minimum = Math.min(...values, Number(sensor.min_threshold))
  let maximum = Math.max(...values, Number(sensor.max_threshold))
  const margin = (maximum - minimum || 1) * 0.15
  minimum -= margin
  maximum += margin
  const range = maximum - minimum || 1
  const x = (index) => padX + (index / Math.max(values.length - 1, 1)) * (width - 2 * padX)
  const y = (value) => padY + ((maximum - value) / range) * (height - 2 * padY)

  return {
    hasData: true,
    points: values.map((value, index) => `${x(index)},${y(value)}`).join(' '),
    minLabel: minimum.toFixed(1),
    maxLabel: maximum.toFixed(1),
    thresholdMinY: y(Number(sensor.min_threshold)),
    thresholdMaxY: y(Number(sensor.max_threshold)),
    lastX: x(values.length - 1),
    lastY: y(values[values.length - 1]),
  }
})

function localizeError(message) {
  if (typeof message !== 'string') return String(message)
  if (message.includes('min_threshold must be less than max_threshold')) {
    return 'Минимальный порог должен быть меньше максимального.'
  }
  if (message === 'Sensor not found') return 'Датчик не найден'
  return message
}

async function request(path, options = {}) {
  const response = await fetch(path, options)
  if (!response.ok) {
    let message = `Ошибка запроса: ${response.status}`
    try {
      const body = await response.json()
      if (Array.isArray(body.detail)) {
        message = body.detail.map((item) => localizeError(item.msg)).join('; ')
      } else if (body.detail) {
        message = localizeError(body.detail)
      }
    } catch {
      // Keep the HTTP status message when the response is not JSON.
    }
    throw new Error(localizeError(message))
  }
  return response.json()
}

async function loadReadings() {
  if (!selectedId.value) {
    readings.value = []
    return
  }
  const data = await request(`/api/sensors/${selectedId.value}/readings?limit=60`)
  readings.value = data.reverse()
}

async function refreshAll() {
  try {
    const [sensorData, alertData, simulation] = await Promise.all([
      request('/api/sensors'),
      request('/api/alerts?active_only=true&limit=30'),
      request('/api/simulation'),
    ])
    sensors.value = sensorData
    alerts.value = alertData
    running.value = simulation.running
    if (!selectedId.value && sensorData.length) {
      selectedId.value = sensorData[0].id
    }
    if (selectedId.value && !sensorData.some((sensor) => sensor.id === selectedId.value)) {
      selectedId.value = sensorData[0]?.id || null
    }
    await loadReadings()
    error.value = ''
  } catch (err) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}

function queueRefresh() {
  if (refreshQueued || disposed) return
  refreshQueued = true
  refreshTimeout = window.setTimeout(() => {
    refreshQueued = false
    refreshAll()
  }, 250)
}

function connectSocket() {
  if (disposed) return
  const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
  socket = new WebSocket(`${protocol}://${window.location.host}/ws/readings`)

  socket.onopen = () => {
    connected.value = true
  }
  socket.onmessage = (event) => {
    try {
      const message = JSON.parse(event.data)
      if (message.type === 'snapshot') {
        sensors.value = message.sensors
        if (!selectedId.value && message.sensors.length) {
          selectedId.value = message.sensors[0].id
        }
      }
      if (['snapshot', 'reading', 'sensor_updated'].includes(message.type)) {
        queueRefresh()
      }
    } catch {
      // Ignore malformed realtime frames and keep the polling fallback.
    }
  }
  socket.onclose = () => {
    connected.value = false
    if (!disposed) {
      reconnectTimer = window.setTimeout(connectSocket, 2000)
    }
  }
  socket.onerror = () => {
    connected.value = false
  }
}

async function toggleSimulation() {
  try {
    const action = running.value ? 'stop' : 'start'
    const data = await request(`/api/simulation/${action}`, { method: 'POST' })
    running.value = data.running
    await refreshAll()
  } catch (err) {
    error.value = err.message
  }
}

async function selectSensor(id) {
  selectedId.value = id
  readings.value = []
  try {
    await loadReadings()
  } catch (err) {
    error.value = err.message
  }
}

function syncThresholdForm() {
  const sensor = selectedSensor.value
  if (!sensor) return
  thresholdDraft.value = {
    min: String(sensor.min_threshold),
    max: String(sensor.max_threshold),
  }
}

watch(selectedId, () => {
  thresholdMessage.value = ''
  syncThresholdForm()
}, { immediate: true })

async function saveThresholds() {
  if (!selectedSensor.value || savingThresholds.value) return

  const minimum = Number(thresholdDraft.value.min)
  const maximum = Number(thresholdDraft.value.max)
  if (!Number.isFinite(minimum) || !Number.isFinite(maximum) || minimum >= maximum) {
    error.value = 'Минимальный порог должен быть меньше максимального.'
    return
  }

  savingThresholds.value = true
  error.value = ''
  thresholdMessage.value = ''
  try {
    const updated = await request(`/api/sensors/${selectedId.value}/thresholds`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        min_threshold: minimum,
        max_threshold: maximum,
      }),
    })
    const index = sensors.value.findIndex((sensor) => sensor.id === updated.id)
    if (index !== -1) sensors.value[index] = updated
    thresholdDraft.value = {
      min: String(updated.min_threshold),
      max: String(updated.max_threshold),
    }
    await refreshAll()
    thresholdMessage.value = 'Пороги обновлены.'
  } catch (err) {
    error.value = err.message
  } finally {
    savingThresholds.value = false
  }
}

function clearThresholdMessage() {
  thresholdMessage.value = ''
}

function sensorName(sensor) {
  return sensor ? sensorNames[sensor.id] || sensor.name : ''
}

function alertText(alert) {
  const names = {
    'Temperature:': 'Температура:',
    'Pressure:': 'Давление:',
    'Vibration:': 'Вибрация:',
  }
  let text = alert.message
  for (const [english, russian] of Object.entries(names)) {
    text = text.replace(english, russian)
  }
  return text.replace(' outside ', ' вне диапазона ')
}

function formatValue(value) {
  if (value === null || value === undefined) return '—'
  return Number(value).toLocaleString('ru-RU', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
}

function formatTime(value) {
  if (!value) return 'Нет данных'
  return new Date(value).toLocaleTimeString('ru-RU', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

function statusLabel(status) {
  return { normal: 'Норма', alert: 'Тревога', no_data: 'Ожидание' }[status] || status
}

function readingsLabel(count) {
  const lastTwo = count % 100
  const last = count % 10
  if (last === 1 && lastTwo !== 11) return `${count} измерение`
  if (last >= 2 && last <= 4 && (lastTwo < 12 || lastTwo > 14)) {
    return `${count} измерения`
  }
  return `${count} измерений`
}

onMounted(() => {
  refreshAll()
  connectSocket()
  refreshTimer = window.setInterval(refreshAll, 15000)
})

onBeforeUnmount(() => {
  disposed = true
  window.clearInterval(refreshTimer)
  window.clearTimeout(reconnectTimer)
  window.clearTimeout(refreshTimeout)
  if (socket) socket.close()
})
</script>

<template>
  <main class="app-shell">
    <header class="topbar">
      <div>
        <h1>CPS Monitor</h1>
        <p class="subtitle">Мониторинг датчиков и контроль порогов</p>
      </div>
      <div class="controls">
        <span class="connection" :class="{ online: connected }">
          <span class="status-dot" />{{ connected ? 'В сети' : 'Подключение' }}
        </span>
        <button type="button" class="primary-button" @click="toggleSimulation">
          {{ running ? 'Остановить симуляцию' : 'Запустить симуляцию' }}
        </button>
      </div>
    </header>

    <section class="summary-grid" aria-label="Сводка по системе">
      <div class="summary-card"><span>Датчики</span><strong>{{ sensors.length }}</strong></div>
      <div class="summary-card"><span>В норме</span><strong class="normal-text">{{ normalCount }}</strong></div>
      <div class="summary-card"><span>Датчики в тревоге</span><strong class="alert-text">{{ alertCount }}</strong></div>
      <div class="summary-card"><span>Симуляция</span><strong>{{ running ? 'Работает' : 'Остановлена' }}</strong></div>
    </section>

    <p v-if="error" class="error-banner">{{ error }}</p>
    <p v-if="loading && !sensors.length" class="empty-state">Подключение к API…</p>

    <section class="sensor-grid" aria-label="Датчики">
      <button
        v-for="sensor in sensors"
        :key="sensor.id"
        type="button"
        class="sensor-card"
        :class="{ selected: selectedId === sensor.id, 'has-alert': sensor.latest_status === 'alert' }"
        @click="selectSensor(sensor.id)"
      >
        <div class="sensor-heading">
          <span>{{ sensorName(sensor) }}</span>
          <span class="status-badge" :class="sensor.latest_status">{{ statusLabel(sensor.latest_status) }}</span>
        </div>
        <div class="sensor-value">{{ formatValue(sensor.latest_value) }} <small>{{ sensor.unit }}</small></div>
        <div class="sensor-meta">{{ sensor.id }} · {{ formatTime(sensor.latest_at) }}</div>
        <div class="threshold">Диапазон {{ sensor.min_threshold }}–{{ sensor.max_threshold }} {{ sensor.unit }}</div>
      </button>
    </section>

    <section v-if="selectedSensor" class="panel threshold-panel">
      <div class="panel-heading">
        <div>
          <h2>Пороги тревоги · {{ sensorName(selectedSensor) }}</h2>
        </div>
        <span class="muted">{{ selectedSensor.unit }}</span>
      </div>
      <form class="threshold-form" @submit.prevent="saveThresholds">
        <label>
          <span>Минимум ({{ selectedSensor.unit }})</span>
          <input
            v-model="thresholdDraft.min"
            type="number"
            step="any"
            required
            :disabled="savingThresholds"
            @input="clearThresholdMessage"
          />
        </label>
        <label>
          <span>Максимум ({{ selectedSensor.unit }})</span>
          <input
            v-model="thresholdDraft.max"
            type="number"
            step="any"
            required
            :disabled="savingThresholds"
            @input="clearThresholdMessage"
          />
        </label>
        <button type="submit" class="primary-button" :disabled="savingThresholds">
          {{ savingThresholds ? 'Сохранение…' : 'Сохранить пороги' }}
        </button>
        <span v-if="thresholdMessage" class="success-text">{{ thresholdMessage }}</span>
      </form>
      <p class="form-hint">Изменения применяются к новым показаниям. История не изменяется.</p>
    </section>

    <section class="content-grid">
      <div class="panel chart-panel">
        <div class="panel-heading">
          <div>
            <h2>{{ selectedSensor ? sensorName(selectedSensor) : 'История датчика' }}</h2>
          </div>
          <span class="muted">{{ readingsLabel(readings.length) }}</span>
        </div>
        <svg v-if="chart.hasData" class="chart" viewBox="0 0 720 230" role="img" aria-label="История показаний датчика">
          <line x1="24" :y1="chart.thresholdMaxY" x2="696" :y2="chart.thresholdMaxY" class="threshold-line" />
          <line x1="24" :y1="chart.thresholdMinY" x2="696" :y2="chart.thresholdMinY" class="threshold-line" />
          <polyline :points="chart.points" class="chart-line" />
          <circle :cx="chart.lastX" :cy="chart.lastY" r="5" class="chart-dot" />
          <text x="24" y="16" class="chart-label">{{ chart.maxLabel }}</text>
          <text x="24" y="222" class="chart-label">{{ chart.minLabel }}</text>
        </svg>
        <div v-else class="empty-state chart-empty">Ожидание показаний…</div>
      </div>

      <div class="panel alerts-panel">
        <div class="panel-heading">
          <div>
            <h2>Активные тревоги</h2>
          </div>
          <span class="alert-count">{{ activeAlerts.length }}</span>
        </div>
        <ul v-if="activeAlerts.length" class="alert-list">
          <li v-for="alert in activeAlerts" :key="alert.id">
            <span class="alert-marker" />
            <div><p>{{ alertText(alert) }}</p><small>{{ formatTime(alert.created_at) }}</small></div>
          </li>
        </ul>
        <div v-else class="empty-state">Активных тревог нет.</div>
      </div>
    </section>

    <footer class="footer">Симулированные данные · Демонстрационный режим · Один рабочий процесс API</footer>
  </main>
</template>
