from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    llm_provider: str = "groq"  # "groq" | "ollama"
    groq_api_key: str = ""
    groq_model: str = "llama-3.1-8b-instant"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:3b"

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
