from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    DB_HOST: str = "localhost"
    DB_PORT: int = 5432
    DB_USER: str = "gasuser"
    DB_PASSWORD: str = "gaspassword"
    DB_NAME: str = "gas_db"
    MINIO_BASE: str = "http://localhost:9000/media"
    MINIO_HOST: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = "minioadmin"
    MINIO_SECRET_KEY: str = "minioadmin"
    MINIO_BUCKET: str = "gas-media"

    REDIS_URL: str = "redis://localhost:6379/0"
    SESSION_COOKIE_NAME: str = "gas_session"
    SESSION_TTL_SECONDS: int = 3600
    SESSION_COOKIE_SECURE: bool = False

    @property
    def DATABASE_URL(self) -> str:
        return (
            f"postgresql+asyncpg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    class Config:
        env_file = ".env"


settings = Settings()
