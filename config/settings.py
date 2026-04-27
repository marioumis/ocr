from pydantic_settings import BaseSettings

class Settings(BaseSettings):
    ocr_language: str = "en"
    ocr_dpi: int = 150
    min_confidence: float = 0.6
    python_service_port: int = 8001

    class Config:
        env_file = ".env"

settings = Settings()