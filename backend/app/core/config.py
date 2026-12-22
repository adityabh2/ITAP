from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PLACEHOLDER_SECRETS = {"", "change-me-in-env", "change-me", "changeme", "secret"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", validate_default=True)

    database_url: str = "postgresql+psycopg://itap:itap@localhost:5432/itap"
    # Signs sign-in tokens. There is no usable default: the application refuses to start without a real value.
    secret_key: str = ""

    @field_validator("secret_key")
    @classmethod
    def _real_secret(cls, v: str) -> str:
        if v.strip().lower() in PLACEHOLDER_SECRETS or len(v.strip()) < 8:
            raise ValueError("SECRET_KEY is not set (or is a placeholder). Set a long random value in the environment "
                             "or .env, e.g. python -c \"import secrets; print(secrets.token_urlsafe(48))\"")
        return v
    # Fernet key used to encrypt SMTP passwords and proctoring evidence at rest.
    encryption_key: str = ""
    access_token_minutes: int = 60 * 8
    # Server-side idle timeout: a token is refused (401, code "session_idle") after this many minutes without an
    # authenticated request. The absolute expiry above still applies. 0 disables the idle check.
    idle_minutes: int = 60
    frontend_url: str = "http://localhost:8080"
    evidence_dir: str = "/data/evidence"
    default_timezone: str = "Asia/Kolkata"
    worker_interval_seconds: int = 5
    cors_origins: str = "http://localhost:8080,http://localhost:5173"
    seed_admin_email: str = "admin@itap.local"
    seed_admin_password: str = ""
    # Optional: seeds the SMTP configuration on first start (it is then managed in the UI).
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_sender_email: str = ""
    smtp_sender_name: str = "TALVO"
    smtp_encryption: str = "starttls"
    # Optional: AI question generation from work modules. Empty key = built-in template generator only.
    anthropic_api_key: str = ""
    question_gen_model: str = "claude-sonnet-5-5"
    question_gen_timeout_seconds: float = 90.0
    # Gemini as an alternative AI provider (integrations/ai/provider.py). With both keys set, AI_PROVIDER
    # ("anthropic" or "gemini") decides; empty = Claude first.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.8-flash"
    ai_provider: str = ""
    # Interactive API docs and the OpenAPI schema are served only when this is true (S-013).
    enable_api_docs: bool = False


settings = Settings()
