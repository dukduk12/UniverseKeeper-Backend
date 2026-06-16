# 실무에서는 이 값들을 .env 파일로 분리하고 python-dotenv 또는 pydantic-settings로 로드해야 한다.
# 예: DATABASE_URL, JWT_SECRET_KEY 등을 절대 코드에 하드코딩하지 말 것.

class Settings:
    DATABASE_URL: str = "postgresql+psycopg://postgres:1234@localhost:5432/postgres"
    JWT_SECRET_KEY: str = "change-this-secret-key"  # 반드시 .env로 분리할 것
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14


settings = Settings()
