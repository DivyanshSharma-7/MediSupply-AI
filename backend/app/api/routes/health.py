"""Health and system readiness endpoints."""

from datetime import datetime, timezone
import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.database import check_db_connection, get_db

router = APIRouter(tags=["Health"])


@router.get("/health")
def health_check(db: Session = Depends(get_db)) -> dict:
    """Verify API availability, SQLite connectivity, and analytics runtime."""
    settings = get_settings()
    db_connected = check_db_connection(db)

    return {
        "status": "ok" if db_connected else "degraded",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
        "database": {
            "engine": "sqlite",
            "connected": db_connected,
        },
        "analytics_runtime": {
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
