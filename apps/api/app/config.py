from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    db_user: str
    db_password: str
    redis_url: str
    admin_token: str
    admin_actor: str
    cors_origins: tuple[str, ...]
    pool_max: int
    live_bucket_seconds: int
    ingest_db_user: str = ""
    ingest_db_password: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        token = os.getenv("ADMIN_TOKEN", "")
        if len(token) < 32:
            raise RuntimeError("ADMIN_TOKEN must be at least 32 characters")
        password = os.getenv("DB_PASSWORD", "")
        if not password:
            raise RuntimeError("DB_PASSWORD is required")
        pool_max = int(os.getenv("DB_POOL_MAX", "10"))
        bucket = int(os.getenv("LIVE_BUCKET_SECONDS", "15"))
        if not 2 <= pool_max <= 50 or not 5 <= bucket <= 60:
            raise RuntimeError("Invalid pool max or live bucket duration")
        ingest_user = os.getenv("INGEST_DB_USER", "")
        ingest_password = os.getenv("INGEST_DB_PASSWORD", "")
        if bool(ingest_user) != bool(ingest_password):
            raise RuntimeError("Set both INGEST_DB_USER and INGEST_DB_PASSWORD, or neither")
        return cls(
            os.getenv("DB_HOST", "localhost"), int(os.getenv("DB_PORT", "5432")),
            os.getenv("DB_NAME", "boxoffice"), os.getenv("DB_USER", "boxoffice_api"),
            password, os.getenv("REDIS_URL", "redis://localhost:6379/0"),
            token, os.getenv("ADMIN_ACTOR", "owner"),
            tuple(x.strip() for x in os.getenv("CORS_ORIGINS", "").split(",") if x.strip()),
            pool_max, bucket, ingest_user, ingest_password,
        )
