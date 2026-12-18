from .models import Alert, Reading, Sensor


DEFAULT_SENSORS = (
    {
        "id": "temp-01",
        "name": "Temperature",
        "kind": "temperature",
        "unit": "°C",
        "min_threshold": 18.0,
        "max_threshold": 28.0,
    },
    {
        "id": "pressure-01",
        "name": "Pressure",
        "kind": "pressure",
        "unit": "bar",
        "min_threshold": 0.8,
        "max_threshold": 1.2,
    },
    {
        "id": "vibration-01",
        "name": "Vibration",
        "kind": "vibration",
        "unit": "mm/s",
        "min_threshold": 0.0,
        "max_threshold": 4.5,
    },
)


def seed_sensors(db) -> None:
    for values in DEFAULT_SENSORS:
        if db.get(Sensor, values["id"]) is None:
            db.add(Sensor(**values))
    db.commit()


def status_for(sensor: Sensor, value: float) -> str:
    if sensor.min_threshold <= value <= sensor.max_threshold:
        return "normal"
    return "alert"


def record_reading(db, sensor: Sensor, value: float) -> Reading:
    reading = Reading(
        sensor_id=sensor.id,
        value=float(value),
        status=status_for(sensor, value),
    )
    db.add(reading)
    db.flush()

    if reading.status == "alert":
        message = (
            f"{sensor.name}: {reading.value:.2f} {sensor.unit} outside "
            f"{sensor.min_threshold:g}–{sensor.max_threshold:g} {sensor.unit}"
        )
        db.add(
            Alert(
                sensor_id=sensor.id,
                reading_id=reading.id,
                message=message,
                severity="warning",
            )
        )
    else:
        db.query(Alert).filter(
            Alert.sensor_id == sensor.id,
            Alert.resolved.is_(False),
        ).update({"resolved": True}, synchronize_session=False)

    db.commit()
    db.refresh(reading)
    return reading


def reading_dict(reading: Reading) -> dict:
    return {
        "id": reading.id,
        "sensor_id": reading.sensor_id,
        "value": reading.value,
        "status": reading.status,
        "created_at": reading.created_at.isoformat(),
    }


def sensor_dict(db, sensor: Sensor) -> dict:
    latest = (
        db.query(Reading)
        .filter(Reading.sensor_id == sensor.id)
        .order_by(Reading.created_at.desc(), Reading.id.desc())
        .first()
    )
    return {
        "id": sensor.id,
        "name": sensor.name,
        "kind": sensor.kind,
        "unit": sensor.unit,
        "min_threshold": sensor.min_threshold,
        "max_threshold": sensor.max_threshold,
        "latest_value": latest.value if latest else None,
        "latest_status": latest.status if latest else "no_data",
        "latest_at": latest.created_at.isoformat() if latest else None,
    }


def alert_dict(alert: Alert) -> dict:
    return {
        "id": alert.id,
        "sensor_id": alert.sensor_id,
        "reading_id": alert.reading_id,
        "message": alert.message,
        "severity": alert.severity,
        "resolved": alert.resolved,
        "created_at": alert.created_at.isoformat(),
    }
