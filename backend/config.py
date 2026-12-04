from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    groq_api_key: str = ""
    groq_model: str = "llama-3.1-8b-instant"

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
