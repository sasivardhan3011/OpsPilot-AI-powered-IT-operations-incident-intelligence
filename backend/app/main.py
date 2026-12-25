import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, intelligence, telemetry
from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import SessionLocal, init_db
from app.services.realtime import ws_manager
from app.services.seeder import seed_initial_data
from app.services.simulator import emit_live_tick
from app.services.telemetry_adapters import export_prometheus_metrics


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        seed_initial_data(db)
    finally:
        db.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        lifespan=lifespan,
    )

    origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(telemetry.router, prefix="/api/v1")
    app.include_router(intelligence.router, prefix="/api/v1")

    @app.get("/health", tags=["System"])
    def health():
        return {"status": "healthy", "service": "opspilot-backend", "version": settings.APP_VERSION}

    @app.get("/metrics", tags=["System"])
    def prometheus_metrics():
        payload, content_type = export_prometheus_metrics()
        return Response(content=payload, media_type=content_type)

    @app.websocket("/api/v1/stream")
    async def realtime_stream(websocket: WebSocket, token: str = ""):
        if token:
            try:
                decode_access_token(token)
            except Exception:
                await websocket.close(code=1008)
                return
        await ws_manager.connect(websocket)
        try:
            while True:
                await asyncio.sleep(4.0)
                db = SessionLocal()
                try:
                    ticks = emit_live_tick(db)
                finally:
                    db.close()
                await websocket.send_json({"type": "telemetry_tick", "ticks": ticks})
        except WebSocketDisconnect:
            ws_manager.disconnect(websocket)
        except Exception:
            ws_manager.disconnect(websocket)

    return app


app = create_app()
