"""Core application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent.parent


class Settings(BaseSettings):
    """Typed configuration for the MediSupply AI backend."""

    app_name: str = "MediSupply AI API"
    app_version: str = "0.1.0"
    environment: str = "development"
    debug: bool = True

    host: str = "0.0.0.0"
    port: int = 8000

    database_url: str = f"sqlite:///{(BASE_DIR / 'medisupply.db').as_posix()}"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Stockout prediction & risk classification thresholds
    forecast_planning_horizon_days: int = 30
    forecast_weight_7d: float = 0.50
    forecast_weight_30d: float = 0.35
    forecast_weight_90d: float = 0.15
    forecast_trend_threshold_pct: float = 10.0
    risk_medium_min_stock_buffer_ratio: float = 1.25
    risk_medium_stockout_window_days: int = 45

    # Expiry monitoring & wastage prediction thresholds
    expiry_critical_days: int = 15
    expiry_high_days: int = 30
    expiry_medium_days: int = 60

    # Smart redistribution & simulated logistics parameters
    redistribution_avg_speed_kmh: float = 55.0
    redistribution_handling_buffer_hours: float = 4.0
    redistribution_transport_safety_buffer_days: int = 3
    redistribution_min_remaining_shelf_life_days: int = 7
    redistribution_max_distance_km: float = 250.0
    redistribution_receiver_target_days: int = 15

    # Intelligent procurement suggestions (simulated lead times & coverage targets)
    procurement_default_lead_time_days: int = 7
    procurement_target_coverage_days: int = 30
    procurement_include_pending_transfers: bool = True

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a clean list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
