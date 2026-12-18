import os
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from .db import Base, create_db_engine, create_session_factory
from .models import Alert, Reading, Sensor
from .realtime import ConnectionManager
from .retention import RetentionWorker
from .schemas import AlertOut, ReadingCreate, ReadingOut, SensorOut, SimulationOut, ThresholdUpdate
from .services import alert_dict, reading_dict, record_reading, seed_sensors, sensor_dict
from .simulator import Simulator


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def create_app(
    database_url: str | None = None,
    autostart: bool | None = None,
    retention_days: int | None = None,
) -> FastAPI:
    database_url = database_url or os.getenv("DATABASE_URL", "sqlite:///./cps_monitor.db")
    if autostart is None:
        autostart = env_bool("SIMULATION_AUTOSTART", True)
    if retention_days is None:
        retention_days = int(os.getenv("RETENTION_DAYS", "7"))

    engine = create_db_engine(database_url)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        Base.metadata.create_all(bind=app.state.engine)
        with app.state.SessionLocal() as db:
            seed_sensors(db)
        await app.state.retention.start()
        if app.state.autostart:
            await app.state.simulator.start()
        try:
            yield
        finally:
            await app.state.simulator.stop()
            await app.state.retention.stop()
            app.state.engine.dispose()

    app = FastAPI(title="CPS Monitor API", version="0.2.0", lifespan=lifespan)
    app.state.engine = engine
    app.state.SessionLocal = session_factory
    app.state.manager = ConnectionManager()
    app.state.autostart = autostart
    app.state.simulator = Simulator(
        app, interval=float(os.getenv("SIMULATION_INTERVAL", "1.0"))
    )
    app.state.retention_days = retention_days
    app.state.retention = RetentionWorker(
        app,
        days=retention_days,
        interval_seconds=float(os.getenv("RETENTION_INTERVAL_SECONDS", "3600")),
    )

    origins = [
        origin.strip()
        for origin in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_db(request: Request):
        db = request.app.state.SessionLocal()
        try:
            yield db
        finally:
            db.close()

    def find_sensor(db: Session, sensor_id: str) -> Sensor:
        sensor = db.get(Sensor, sensor_id)
        if sensor is None:
            raise HTTPException(status_code=404, detail="Sensor not found")
        return sensor

    @app.get("/")
    def root():
        return {"service": "CPS Monitor API", "docs": "/docs"}

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/sensors", response_model=list[SensorOut])
    def list_sensors(db: Session = Depends(get_db)):
        sensors = db.query(Sensor).order_by(Sensor.id).all()
        return [sensor_dict(db, sensor) for sensor in sensors]

    @app.patch("/api/sensors/{sensor_id}/thresholds", response_model=SensorOut)
    async def update_thresholds(
        sensor_id: str,
        payload: ThresholdUpdate,
        request: Request,
        db: Session = Depends(get_db),
    ):
        sensor = find_sensor(db, sensor_id)
        sensor.min_threshold = payload.min_threshold
        sensor.max_threshold = payload.max_threshold
        db.commit()
        db.refresh(sensor)
        updated = sensor_dict(db, sensor)
        await request.app.state.manager.broadcast(
            {"type": "sensor_updated", "sensor": updated}
        )
        return updated

    @app.get("/api/sensors/{sensor_id}/readings", response_model=list[ReadingOut])
    def reading_history(
        sensor_id: str,
        limit: int = Query(50, ge=1, le=500),
        db: Session = Depends(get_db),
    ):
        find_sensor(db, sensor_id)
        readings = (
            db.query(Reading)
            .filter(Reading.sensor_id == sensor_id)
            .order_by(Reading.created_at.desc(), Reading.id.desc())
            .limit(limit)
            .all()
        )
        return [reading_dict(reading) for reading in readings]

    @app.post("/api/sensors/{sensor_id}/readings", response_model=ReadingOut)
    async def add_reading(
        sensor_id: str,
        payload: ReadingCreate,
        request: Request,
        db: Session = Depends(get_db),
    ):
        sensor = find_sensor(db, sensor_id)
        reading = record_reading(db, sensor, payload.value)
        message = {"type": "reading", "sensor": sensor_dict(db, sensor)}
        await request.app.state.manager.broadcast(message)
        return reading_dict(reading)

    @app.get("/api/alerts", response_model=list[AlertOut])
    def list_alerts(
        limit: int = Query(30, ge=1, le=200),
        active_only: bool = False,
        db: Session = Depends(get_db),
    ):
        query = db.query(Alert)
        if active_only:
            query = query.filter(Alert.resolved.is_(False))
        alerts = query.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit).all()
        return [alert_dict(alert) for alert in alerts]

    @app.get("/api/simulation", response_model=SimulationOut)
    def simulation_state(request: Request):
        return {"running": request.app.state.simulator.running}

    @app.post("/api/simulation/start", response_model=SimulationOut)
    async def start_simulation(request: Request):
        await request.app.state.simulator.start()
        return {"running": request.app.state.simulator.running}

    @app.post("/api/simulation/stop", response_model=SimulationOut)
    async def stop_simulation(request: Request):
        await request.app.state.simulator.stop()
        return {"running": request.app.state.simulator.running}

    @app.websocket("/ws/readings")
    async def readings_socket(websocket: WebSocket):
        manager = websocket.app.state.manager
        await manager.connect(websocket)
        try:
            with websocket.app.state.SessionLocal() as db:
                sensors = db.query(Sensor).order_by(Sensor.id).all()
                await websocket.send_json(
                    {
                        "type": "snapshot",
                        "sensors": [sensor_dict(db, sensor) for sensor in sensors],
                    }
                )
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            pass
        finally:
            manager.disconnect(websocket)

    return app


app = create_app()
