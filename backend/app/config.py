"""Application configuration.

All runtime settings are read from the environment with safe development defaults so that
a fresh clone always boots. Settings that MUST change before any real deployment log a
warning at startup rather than failing — see :func:`warn_on_insecure_defaults`.
"""

import logging

from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

#: Sentinel value for the development JWT secret. Never use this outside local demos.
DEV_JWT_SECRET = (
    "dev-only-insecure-secret-change-me"  # nosec - documented dev-only default
)


class Settings(BaseSettings):
    """Runtime settings for the HRIS backend.

    Attributes:
        database_url: SQLAlchemy connection string. Defaults to a local SQLite file.
        jwt_secret: HMAC signing key for access tokens. MUST be overridden in production.
        jwt_algorithm: JWT signing algorithm.
        access_token_expire_minutes: Access token lifetime.
        cors_origins: Comma-separated list of permitted browser origins.
        demo_mode: When true, the seeder runs and the login page shows demo credentials.
        demo_password: Password assigned to every seeded demo user when ``demo_mode`` is on.
        app_version: Reported by ``GET /api/health``.
    """

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    database_url: str = "sqlite:///./hris.db"
    jwt_secret: str = DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 480
    cors_origins: str = "http://localhost:5173,http://localhost:5174"
    demo_mode: bool = True
    # Dev-only default. Seeded demo accounts use this; it is never a production credential.
    demo_password: str = "Password123!"  # nosec - documented demo-only default
    app_version: str = "1.0.0"

    @property
    def cors_origin_list(self) -> list[str]:
        """Return ``cors_origins`` split into a list of trimmed origins."""
        return [
            origin.strip() for origin in self.cors_origins.split(",") if origin.strip()
        ]


settings = Settings()


def warn_on_insecure_defaults() -> None:
    """Log a prominent warning when insecure development defaults are still in effect.

    Called once from the application lifespan. Deliberately warns rather than raising so a
    fresh clone with no ``.env`` still boots for evaluation.
    """
    if settings.jwt_secret == DEV_JWT_SECRET:
        logger.warning(
            "JWT_SECRET is the built-in development default. Set JWT_SECRET before any "
            "non-demo deployment."
        )
    if settings.demo_mode:
        logger.warning(
            "DEMO_MODE is on: demo accounts are seeded and credential hints are exposed on "
            "the login page. Set DEMO_MODE=false for any real deployment."
        )
