import asyncio
import logging
import random

from .models import Sensor
from .services import record_reading, sensor_dict


class Simulator:
    def __init__(self, app, interval: float = 1.0) -> None:
        self.app = app
        self.interval = max(0.2, interval)
        self.task = None
        self.running = False
        self.values = {}

    async def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        self.running = False
        task = self.task
        self.task = None
        if task is not None:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    async def _run(self) -> None:
        try:
            while self.running:
                messages = []
                with self.app.state.SessionLocal() as db:
                    sensors = db.query(Sensor).order_by(Sensor.id).all()
                    for sensor in sensors:
                        value = self._next_value(sensor)
                        record_reading(db, sensor, value)
                        messages.append(
                            {"type": "reading", "sensor": sensor_dict(db, sensor)}
                        )
                for message in messages:
                    await self.app.state.manager.broadcast(message)
                await asyncio.sleep(self.interval)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.running = False
            logging.exception("Simulation loop stopped")

    def _next_value(self, sensor: Sensor) -> float:
        configs = {
            "temp-01": (22.0, 0.35, 8.0, 0.0, 45.0),
            "pressure-01": (1.0, 0.025, 0.45, 0.2, 1.8),
            "vibration-01": (2.0, 0.18, 4.0, 0.0, 12.0),
        }
        base, step, spike, lower, upper = configs.get(
            sensor.id, (0.0, 0.1, 1.0, -100.0, 100.0)
        )
        current = self.values.get(sensor.id, base)
        current += (base - current) * 0.08 + random.uniform(-step, step)
        if random.random() < 0.035:
            current += random.choice((-1.0, 1.0)) * spike
        current = max(lower, min(upper, current))
        self.values[sensor.id] = current
        return round(current, 2)
