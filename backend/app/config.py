"""Application configuration.

All values can be set with environment variables (or a .env file at the
repository root / backend directory). No secret is hardcoded here.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(REPO_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # --- Application -------------------------------------------------------
    app_name: str = "Twiggy Genie"
    env: str = "development"
    debug: bool = False
    enable_docs: bool = True
    log_level: str = "INFO"

    # --- Database ----------------------------------------------------------
    # Empty DATABASE_URL -> SQLite fallback at SQLITE_PATH.
    # PostgreSQL example: postgresql://user:pass@host:5432/twiggy
    database_url: str = ""
    sqlite_path: str = str(BACKEND_DIR / "data" / "twiggy.db")

    # --- Dataset -----------------------------------------------------------
    dataset_dir: str = str(REPO_ROOT)
    auto_seed: bool = True

    # --- Auth --------------------------------------------------------------
    auth_token_ttl_seconds: int = 3 * 24 * 3600  # 72 hours

    # --- Commerce rules ----------------------------------------------------
    confirmation_ttl_seconds: int = 300  # 5 minutes
    delivery_fee_inr: float = 29.0
    tax_rate: float = 0.05  # GST 5% on food subtotal
    high_value_threshold_inr: float = 2000.0
    avg_speed_kmh: float = 24.0  # configurable urban travel speed assumption
    pickup_buffer_minutes: float = 0.0
    max_item_quantity: int = 20
    max_cart_lines: int = 15

    # --- Order lifecycle simulation ----------------------------------------
    # 1.0 = real time. 60.0 = one simulated minute passes every real second.
    order_time_scale: float = 1.0
    order_stage_auto_advance: bool = True

    # --- Network -----------------------------------------------------------
    port: int = 8000
    mcp_server_url: str = ""  # default: http://127.0.0.1:{PORT}/mcp
    public_base_url: str = ""
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001"
    cors_origin_regex: str = r"https://([a-z0-9-]+\.)*(vercel\.app|agent37\.app)"
    enable_dev_routes: bool = True

    # --- LLM (OpenAI-compatible API; provider configurable) ----------------
    llm_provider: str = "openai"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_base_url: str = ""
    llm_temperature: float = 0.2
    llm_max_tokens: int = 1500
    llm_max_tool_rounds: int = 8
    llm_input_cost_per_1m: float = 0.0
    llm_output_cost_per_1m: float = 0.0

    # --- Agent limits ------------------------------------------------------
    max_tool_result_chars: int = 12000

    @property
    def mcp_url(self) -> str:
        if self.mcp_server_url:
            return self.mcp_server_url
        return f"http://127.0.0.1:{self.port}/mcp"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def dataset_path(self) -> Path:
        return Path(self.dataset_dir)


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
