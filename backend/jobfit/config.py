from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    jobfit_mode: Literal["demo", "openai"] = "demo"
    jobfit_db_path: Path = Path("data/jobfit.sqlite3")
    jobfit_openai_model: str = "gpt-4.1-mini"
    jobfit_interview_research_model: str = ""
    jobfit_transcription_model: str = "gpt-transcribe"
    jobfit_openai_daily_call_limit: int = Field(default=100, ge=1, le=10_000)
    openai_api_key: SecretStr | None = None
    jobfit_gmail_client_id: str = ""
    jobfit_gmail_client_secret: SecretStr | None = None
    jobfit_automation_token: SecretStr | None = None

    @model_validator(mode="after")
    def validate_provider(self):
        if self.jobfit_mode == "openai" and (
            self.openai_api_key is None or not self.openai_api_key.get_secret_value().strip()
        ):
            raise ValueError("Set OPENAI_API_KEY in the backend environment for OpenAI mode.")
        return self

    @property
    def database_path(self) -> Path:
        return ROOT / self.jobfit_db_path
