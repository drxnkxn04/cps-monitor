from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import create_app
from app.models import Alert, Reading, Sensor
from app.retention import prune_history


def test_prune_history_removes_old_readings_and_their_alerts(tmp_path):
    app = create_app(
        database_url=f"sqlite:///{tmp_path / 'retention.db'}",
        autostart=False,
        retention_days=0,
    )

    with TestClient(app):
        with app.state.SessionLocal() as db:
            sensor = db.get(Sensor, "temp-01")
            now = datetime.now(timezone.utc)
            old_reading = Reading(
                sensor_id=sensor.id,
                value=35.0,
                status="alert",
                created_at=now - timedelta(days=30),
            )
            recent_reading = Reading(
                sensor_id=sensor.id,
                value=22.0,
                status="normal",
                created_at=now,
            )
            db.add_all([old_reading, recent_reading])
            db.flush()
            db.add(
                Alert(
                    sensor_id=sensor.id,
                    reading_id=old_reading.id,
                    message="Old alert",
                    severity="warning",
                    created_at=old_reading.created_at,
                )
            )
            db.commit()
            old_id = old_reading.id
            recent_id = recent_reading.id

            prune_history(db, days=7)

            assert db.get(Reading, old_id) is None
            assert db.get(Reading, recent_id) is not None
            assert db.query(Alert).count() == 0
