"""Shared Pydantic types: e-mail, response base model, pagination envelope and common responses."""
import re
from typing import Annotated, Any, Generic, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, model_validator

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _email(v: str) -> str:
    v = (v or "").strip().lower()
    if len(v) > 254 or not _EMAIL.match(v):
        raise ValueError("Enter a valid e-mail address")
    return v


# Accepts internal domains such as company.local, which EmailStr rejects as "special-use".
Email = Annotated[str, AfterValidator(_email)]

# Keys that must never appear in an API response, at any depth.
SECRET_KEYS = frozenset({"password", "password_hash", "token_hash", "secret", "secret_key", "smtp_password",
                         "password_encrypted", "api_key", "key_encrypted", "anthropic_api_key", "gemini_api_key", "storage_key", "encryption_key"})


def strip_secrets(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: strip_secrets(v) for k, v in value.items() if k not in SECRET_KEYS}
    if isinstance(value, list):
        return [strip_secrets(v) for v in value]
    return value


class ApiModel(BaseModel):
    """Base for response models. Known fields are declared with types; fields the frontend reads that are not
    modelled yet pass through (extra="allow"), except secret-looking keys, which are always dropped."""
    model_config = ConfigDict(extra="allow", from_attributes=True)

    @model_validator(mode="before")
    @classmethod
    def _no_secrets(cls, data: Any) -> Any:
        return strip_secrets(data) if isinstance(data, dict) else data


T = TypeVar("T")


class Page(ApiModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int
    total_pages: int = 1

    @model_validator(mode="after")
    def _pages(self):
        self.total_pages = max(1, -(-self.total // self.page_size)) if self.page_size else 1
        return self


class OkResponse(ApiModel):
    ok: bool


class IdResponse(ApiModel):
    id: int
