# CPS Monitor

Pet-проект для мониторинга датчиков. Симулируются температура, давление и вибрация. Показания сохраняются в базе, проверяются по настраиваемым порогам и отображаются на дашборде.

Интерфейс на русском. API и идентификаторы в коде — на английском.

## Скриншоты

### Дашборд

![Дашборд CPS Monitor](docs/dashboard.png)

### Пример тревоги

![Пример тревоги](docs/alert.png)

### Настройка порогов

![Настройка порогов](docs/thresholds.png)

## Возможности

- симулятор трёх датчиков;
- live-обновления через WebSocket;
- история показаний и SVG-графики;
- алерты при выходе за порог;
- редактирование порогов из интерфейса;
- SQLite локально и PostgreSQL через Docker;
- автоочистка старых данных;
- тесты и CI.

## Стек

Python, FastAPI, SQLAlchemy, WebSockets, Vue 3, Vite, PostgreSQL, Docker.

## Структура

- `backend/app` — API, база, симулятор, WebSocket и очистка данных.
- `frontend/src` — дашборд.
- `backend/tests` — тесты.
- `.github/workflows/ci.yml` — CI.

## Запуск через Docker

Требуется Docker Desktop:

```powershell
docker compose up --build
```

Открыть `http://localhost:5173`.

## Локальный запуск

Требуется Python 3.12+ и Node.js 20+.

### Backend — Windows PowerShell

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Frontend — второй терминал

```powershell
cd frontend
npm ci
npm run dev
```

Открыть `http://localhost:5173`.

Для macOS/Linux вместо полного пути к Python использовать `source .venv/bin/activate` и обычный `python`.

## Настройки

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `DATABASE_URL` | `sqlite:///./cps_monitor.db` | База данных |
| `SIMULATION_AUTOSTART` | `true` | Автозапуск симулятора |
| `SIMULATION_INTERVAL` | `1.0` | Интервал симуляции, секунды |
| `RETENTION_DAYS` | `7` | Срок хранения данных; `0` отключает очистку |
| `RETENTION_INTERVAL_SECONDS` | `3600` | Интервал очистки |
| `CORS_ORIGINS` | Локальные адреса Vite | Разрешённые источники через запятую |

Пример PostgreSQL URL:

```text
postgresql+psycopg://user:password@localhost:5432/cps_monitor
```

## API

| Метод | Путь | Назначение |
| --- | --- | --- |
| `GET` | `/api/health` | Состояние API |
| `GET` | `/api/sensors` | Датчики и последние показания |
| `PATCH` | `/api/sensors/{id}/thresholds` | Изменить пороги |
| `GET` | `/api/sensors/{id}/readings?limit=50` | История показаний |
| `POST` | `/api/sensors/{id}/readings` | Передать показание `{"value": 22.5}` |
| `GET` | `/api/alerts?active_only=true` | Активные алерты |
| `GET` | `/api/simulation` | Состояние симулятора |
| `POST` | `/api/simulation/start` | Запустить симуляцию |
| `POST` | `/api/simulation/stop` | Остановить симуляцию |
| `WS` | `/ws/readings` | Live-события |

Для изменения порогов нужны оба значения: `min_threshold < max_threshold`. Новые пороги применяются к последующим показаниям, история не изменяется.

WebSocket отправляет события `snapshot`, `reading` и `sensor_updated`.

Документация Swagger: `http://localhost:8000/docs`.

## Тесты

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
```

Тесты используют временную SQLite-базу. Симулятор и очистка данных во время тестов не запускаются.

## CI

`.github/workflows/ci.yml` запускает backend-тесты и production-сборку frontend при push и pull request в `main`.

## Ограничения

- Симулятор рассчитан на один worker API.
- По умолчанию данные хранятся семь дней.
- Аутентификации, TLS и rate limiting пока нет.
- Для подключения реальных устройств сначала нужна аутентификация.

Дополнительные настройки находятся в `.env.example`.
