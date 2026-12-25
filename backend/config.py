from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    mongodb_uri: str = "mongodb://localhost:27017"
    db_name: str = "chat_application"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Path to the Firebase Admin SDK service-account JSON (kept out of git).
    google_application_credentials: str = ""
    # Seconds a new WebSocket may stay unauthenticated before being closed.
    ws_auth_timeout_seconds: float = 10.0

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def credentials_path(self) -> Path | None:
        if not self.google_application_credentials:
            return None
        p = Path(self.google_application_credentials)
        return p if p.is_absolute() else (BACKEND_DIR / p)


settings = Settings()
