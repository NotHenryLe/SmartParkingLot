"""Runtime configuration. Everything comes from the environment (NFR-8: no
default passwords for anything that grants access).
"""

from functools import lru_cache

from pydantic import Field, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # A refused setting is reported in the log: by its name, never with its value.
        hide_input_in_errors=True,
    )

    app_name: str = "Smart Parking Lot Platform"
    version: str = "1.0.0"
    environment: str = "development"
    log_level: str = "INFO"

    # --- Postgres / TimescaleDB -------------------------------------------
    postgres_host: str = "db"
    postgres_port: int = 5432
    postgres_db: str = "spl"
    postgres_user: str = "spl"
    postgres_password: str = ""
    #: Spec 2026-09-26 section 4.4: a statement that waits longer than this for a
    #: lock fails with SQLSTATE 55P03 instead of hanging its request, the MQTT
    #: ingest loop or the mock's startup reset. 0 means no limit, as in Postgres.
    db_lock_timeout_ms: int = Field(default=5000, ge=0)

    # --- Redis -------------------------------------------------------------
    redis_url: str = "redis://redis:6379/0"

    # --- MQTT --------------------------------------------------------------
    mqtt_host: str = "mosquitto"
    mqtt_port: int = 1883
    mqtt_username: str = "backend"
    mqtt_password: str = ""
    mqtt_client_id: str = "spl-backend"
    mqtt_keepalive: int = 30

    # --- Auth --------------------------------------------------------------
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 30
    refresh_token_days: int = 7
    #: Seeded on first boot only. Absent -> no admin user is created, and the
    #: operator must run scripts/create_user.py. There is deliberately no
    #: fallback password.
    admin_username: str = "admin"
    admin_password: str = ""

    #: Spec 2026-09-18 section 3.2: the token the mock presents to
    #: POST /api/internal/sim/reset. Unset, that route answers 404.
    sim_control_token: str | None = None

    #: Plan 5b: the secret behind the gate cameras' tokens (services/gate_capture.py).
    #: Unset, the route they send their photos to answers 404.
    gate_capture_secret: str | None = None

    # --- Recognizer service (plan 4c) ---------------------------------------
    recognizer_url: str = "http://recognizer:8000"
    recognizer_timeout_s: float = 30.0
    #: Plan 5b: a vehicle waits at the gate, so its photo gets less time than an upload.
    #: Not answered by then, the photo counts as not analysed.
    gate_analysis_timeout_s: float = 5.0
    #: Plan 5b: how long an exit tap waits for a photo that has not started to arrive.
    exit_capture_grace_s: float = 5.0

    # --- Behaviour thresholds (doc 01 section 5.2, doc 02) -----------------
    node_offline_after_s: int = Field(
        default=18,
        description=(
            "FR-5.7, FR-6.5: a node whose heartbeat stops for this long is "
            "offline, and its slots go UNKNOWN. Driven by heartbeats and LWT, "
            "not by how recently the node happened to report a slot. "
            "Sized against a 5 s heartbeat so it still tolerates three missed "
            "beats (doc 01 section 4.3 item 9, which exists to stop a flaky "
            "link flapping the board) while leaving room for the scheduler "
            "tick inside the 30 s the requirement allows: 18 + 5 = 23 s worst "
            "case. At the 10 s heartbeat this started with, those two rules "
            "cannot both hold - 3 missed beats is already 30 s before the "
            "sweep has run."
        ),
    )
    source_silence_after_s: int = Field(
        default=150,
        description=(
            "How long one source may say nothing about a slot before its opinion "
            "is dropped. Deliberately much larger than node_offline_after_s: doc "
            "06 section 4.3 requires nodes to emit only on state change plus a "
            "60 s keep-alive, so a healthy source is routinely silent for a full "
            "minute. Must exceed two keep-alive intervals, or an unchanged slot "
            "looks like a dead sensor. This is the backstop for a node that is "
            "heartbeating while its pipeline has stalled; outright node death is "
            "caught far sooner by the LWT."
        ),
    )
    board_stale_after_s: int = Field(default=30, description="FR-9.6.")
    pending_session_timeout_s: int = Field(default=60, description="FR-4.3.")
    barrier_auto_close_s: int = Field(default=15, description="FR-1.3.")
    card_not_returned_after_h: int = Field(default=24, description="FR-2.4.")
    sim_open_session_max_h: int = Field(
        default=2,
        description=(
            "Spec 2026-09-17 section 3.5: an OPEN simulated session older than "
            "this is closed with no fee. Longer than any mock journey, and well "
            "under card_not_returned_after_h, so a simulated card is released "
            "before that sweep would block it."
        ),
    )
    link_window_min_s: int = Field(default=5, description="Doc 01 section 5.3.")
    link_window_max_s: int = Field(default=120, description="Doc 01 section 5.3.")
    unlink_grace_s: int = Field(default=180, description="Doc 01 section 5.3.")
    dedupe_ttl_s: int = Field(default=600, description="Doc 06 section 6: 10 min.")

    # --- Storage -----------------------------------------------------------
    media_dir: str = "/app/media"
    media_retention_days: int = 30

    # --- HTTP --------------------------------------------------------------
    cors_origins: str = "http://localhost:3000"
    board_id: str = "board-1"

    @field_validator("jwt_secret")
    @classmethod
    def _secret_must_be_set(cls, v: str) -> str:
        if not v or len(v) < 32:
            raise ValueError(
                "JWT_SECRET must be set to at least 32 characters. "
                "Generate one with: openssl rand -hex 32"
            )
        return v

    @field_validator("sim_control_token", "gate_capture_secret")
    @classmethod
    def _unset_or_long(cls, v: str | None, info: ValidationInfo) -> str | None:
        """Blank means unset. A short one is refused, as a short JWT_SECRET is: it
        is all that stands between the network and closing or making sessions."""
        if v is None or not v.strip():
            return None
        if len(v) < 32:
            raise ValueError(
                f"{info.field_name.upper()} must be empty or at least 32 characters. "
                "Generate one with: openssl rand -hex 32"
            )
        return v

    @model_validator(mode="after")
    def _sim_sessions_close_before_their_cards_block(self) -> "Settings":
        """Spec 2026-09-26 section 6.2: the hourly sim sweep must close a
        simulated session before sweep_cards_not_returned could block its card.
        The mock's CARD_REST_S (3 h) assumes the 2 h default."""
        if not 0 < self.sim_open_session_max_h < self.card_not_returned_after_h:
            raise ValueError(
                "SIM_OPEN_SESSION_MAX_H must be above 0 and below CARD_NOT_RETURNED_AFTER_H "
                f"(got {self.sim_open_session_max_h} and {self.card_not_returned_after_h})"
            )
        return self

    @property
    def database_url(self) -> str:
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def sync_database_url(self) -> str:
        """Alembic and the seed script use the sync driver."""
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
