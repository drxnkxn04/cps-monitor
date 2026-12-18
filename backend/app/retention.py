import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, or_, select

from .models import Alert, Reading


def prune_history(db, days: int) -> None:
    """Delete old alerts and readings while preserving recent telemetry."""
    if days <= 0:
        return

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    old_reading_ids = select(Reading.id).where(Reading.created_at < cutoff)
    db.execute(
        delete(Alert).where(
            or_(
                Alert.created_at < cutoff,
                Alert.reading_id.in_(old_reading_ids),
            )
        )
    )
    db.execute(delete(Reading).where(Reading.created_at < cutoff))
    db.commit()


class RetentionWorker:
    def __init__(self, app, days: int, interval_seconds: float = 3600) -> None:
        self.app = app
        self.days = days
        self.interval_seconds = max(1.0, interval_seconds)
        self.task = None
        self.running = False

    async def start(self) -> None:
        if self.running or self.days <= 0:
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
                with self.app.state.SessionLocal() as db:
                    prune_history(db, self.days)
                await asyncio.sleep(self.interval_seconds)
        except asyncio.CancelledError:
            raise
        except Exception:
            self.running = False
            logging.exception("Retention worker stopped")
