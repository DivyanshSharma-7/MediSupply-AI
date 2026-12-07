"""FastAPI entrypoint for MediSupply AI."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.batches import router as batches_router
from app.api.routes.consumption import router as consumption_router
from app.api.routes.expiry import router as expiry_router
from app.api.routes.facilities import router as facilities_router
from app.api.routes.health import router as health_router
from app.api.routes.inventory import router as inventory_router
from app.api.routes.medicines import router as medicines_router
from app.api.routes.predictions import router as predictions_router
from app.api.routes.procurement import router as procurement_router
from app.api.routes.redistribution import router as redistribution_router
from app.core.config import get_settings
from app.db.database import init_db

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and startup resources."""
    init_db()
    yield


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    debug=settings.debug,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router, prefix="/api/v1")
app.include_router(facilities_router, prefix="/api/v1")
app.include_router(medicines_router, prefix="/api/v1")
app.include_router(inventory_router, prefix="/api/v1")
app.include_router(batches_router, prefix="/api/v1")
app.include_router(consumption_router, prefix="/api/v1")
app.include_router(predictions_router, prefix="/api/v1")
app.include_router(expiry_router, prefix="/api/v1")
app.include_router(redistribution_router, prefix="/api/v1")
app.include_router(procurement_router, prefix="/api/v1")


@app.get("/")
def root() -> dict:
    """Basic root endpoint with API metadata."""
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": "/api/v1/health",
    }
