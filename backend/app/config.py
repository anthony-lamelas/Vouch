"""Application settings, loaded from environment variables or a .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    # A .env in the repo root or in backend/ both work; the closer one wins.
    model_config = SettingsConfigDict(
        env_file=(str(_REPO_ROOT / ".env"), ".env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["local", "test", "production"] = "local"
    app_base_url: str = "http://localhost:8000"
    database_url: str = "postgresql+psycopg://vouch:vouch@localhost:5432/vouch"

    # Auth. Supabase Auth issues the JWTs; the API verifies them via JWKS.
    auth_disabled: bool = False
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_jwt_secret: str = Field(default="", description="HS256 fallback for legacy projects")
    allowed_emails: str = Field(
        default="",
        description="Extra logins allowed to use the API besides the demo team, comma-separated",
    )
    allowed_email_domains: str = Field(
        default="",
        description="Email domains whose logins may use the API, comma-separated (e.g. "
        "'cognition.ai'). A valid Supabase session alone is not enough",
    )

    # Slack
    slack_bot_token: str = ""
    slack_signing_secret: str = ""
    slack_demo_user_id: str = Field(
        default="", description="Fallback Slack user for demo routing when no email match is found"
    )
    slack_route_to_requester: bool = Field(
        default=True,
        description=(
            "Demo routing: DM the recruiter who made the request, found in Slack by their login "
            "email, instead of the employee. Falls back to SLACK_DEMO_USER_ID."
        ),
    )

    # LLM

    # Admin / seed
    admin_token: str = ""
    seed_on_start: bool = Field(
        default=False, description="Seed an empty database at startup (docker compose convenience)"
    )
    seed_random_seed: int = 42
    seed_contact_count: int = 3000
    seed_employee_count: int = 40
    demo_recruiter_email: str = Field(
        default="", description="Login email that owns the R&D and Customer Engineering roles"
    )
    demo_recruiter_name: str = ""
    demo_recruiter_teammates: str = Field(
        default="",
        description="Other logins on the demo recruiter's team, comma-separated 'email:Name'. "
        "Everyone on the team sees the same 'My roles' and 'My requests'",
    )
    demo_booking_url: str = Field(
        default="",
        description="Scheduling link sent to the employee to pass on once the candidate says "
        "they're interested. Used for every recruiter in the demo so any reviewer's request ends "
        "at the same booking page; per-recruiter links live on recruiter.booking_url",
    )
    demo_employee_email: str = Field(
        default="", description="Email for the seeded 'Bob' employee; defaults to a synthetic one"
    )

    @model_validator(mode="after")
    def _no_disabled_auth_in_production(self) -> Self:
        if self.app_env == "production" and self.auth_disabled:
            raise ValueError("AUTH_DISABLED must not be set when APP_ENV=production")
        return self

    @property
    def slack_enabled(self) -> bool:
        return bool(self.slack_bot_token and self.slack_signing_secret)


@lru_cache
def get_settings() -> Settings:
    return Settings()
