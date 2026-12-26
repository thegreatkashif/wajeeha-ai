"""
Typed configuration for Wajeeha AI.

Non-secret behavior lives in config.yaml. Secrets (API keys, tokens) live
in a local .env file (see .env.example) and are never written to disk by
the app itself.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "config.yaml"


class Secrets(BaseSettings):
    """Loaded from environment / .env. Never logged, never persisted elsewhere."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    anthropic_api_key: str | None = Field(default=None, alias="ANTHROPIC_API_KEY")
    openai_api_key: str | None = Field(default=None, alias="OPENAI_API_KEY")
    gemini_api_key: str | None = Field(default=None, alias="GEMINI_API_KEY")
    openrouter_api_key: str | None = Field(default=None, alias="OPENROUTER_API_KEY")
    home_assistant_token: str | None = Field(default=None, alias="HOME_ASSISTANT_TOKEN")
    mqtt_password: str | None = Field(default=None, alias="MQTT_PASSWORD")


class LLMProviderConfig(BaseModel):
    model: str
    max_tokens: int = 4096
    base_url: str | None = None


class ShortTermConfig(BaseModel):
    max_turns: int = 40


class LongTermConfig(BaseModel):
    db_path: str = "./data/long_term.sqlite3"


class SemanticConfig(BaseModel):
    enabled: bool = True
    chroma_path: str = "./data/chroma"
    embedding_model: str = "all-MiniLM-L6-v2"
    collection_name: str = "wajeeha_semantic"


class MemoryConfig(BaseModel):
    short_term: ShortTermConfig
    long_term: LongTermConfig
    semantic: SemanticConfig


class HomeAssistantConfig(BaseModel):
    base_url: str


class MqttConfig(BaseModel):
    host: str = "home-server"
    port: int = 1883
    username: str | None = None


class HomeAgentConfig(BaseModel):
    enabled: bool = True
    home_assistant: HomeAssistantConfig
    default_room: str = "living_room"
    mqtt: MqttConfig = Field(default_factory=MqttConfig)


class VoiceConfig(BaseModel):
    speaker_consented: bool = False
    clone_timeout: float = Field(default=4.0, gt=0, le=120)
    enabled: bool = False
    reference_samples_dir: str = "./voice_samples"
    model: str = "xtts_v2"
    language: str = "en"
    output_dir: str = "./data/voice_out"


class CodingAgentConfig(BaseModel):
    memory_mb: int = Field(1024, ge=128, le=8192)
    timeout_seconds: float = Field(30, gt=0, le=600)
    output_bytes: int = Field(65536, ge=64, le=1048576)
    enabled: bool = True
    workspace_root: str = "./workspace"
    safe_shell_commands: list[str] = Field(default_factory=list)
    require_confirmation_for_writes: bool = True


class AgentsConfig(BaseModel):
    coding: CodingAgentConfig
    home: HomeAgentConfig


class PlannerConfig(BaseModel):
    max_plan_steps: int = 12
    max_retries_per_step: int = 2
    reflect_after_each_step: bool = True


class LoggingConfig(BaseModel):
    level: str = "INFO"
    log_dir: str = "./logs"


class LLMConfig(BaseModel):
    planner_provider: str | None = None
    default_provider: str
    providers: dict[str, LLMProviderConfig]


class SecurityConfig(BaseModel):
    allow_cloud: bool = False
    allow_home: bool = False
    automatic_local: bool = True
    daily_backup: bool = False


class LocalConfig(BaseModel):
    organizer: bool = True
    documents: bool = True
    timezone: str | None = None
    quiet_start: int = Field(default=23, ge=0, le=23)
    quiet_end: int = Field(default=7, ge=0, le=23)


class IntegrationConfig(BaseModel):
    web_hosts: list[str] = Field(default_factory=list)
    mail_host: str = ""
    apps: dict[str, str] = Field(default_factory=dict)
    screen: bool = False
    camera: bool = False
    ocr: bool = False
    ocr_languages: str = "eng"


class ComputerConfig(BaseModel):
    enabled: bool = True
    headless: bool = False
    web_hosts: list[str] = Field(default_factory=list)


class AppConfig(BaseModel):
    computer: ComputerConfig = Field(default_factory=ComputerConfig)
    integrations: IntegrationConfig = Field(default_factory=IntegrationConfig)
    local: LocalConfig = Field(default_factory=LocalConfig)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    llm: LLMConfig
    memory: MemoryConfig
    agents: AgentsConfig
    planner: PlannerConfig
    logging: LoggingConfig
    voice: VoiceConfig = Field(default_factory=VoiceConfig)


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(
            f"Config file not found at {path}. Copy config/config.yaml.example "
            "if it's missing, or restore the default."
        )
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache(maxsize=1)
def get_config() -> AppConfig:
    raw = _load_yaml(CONFIG_PATH)
    return AppConfig(**raw)


@lru_cache(maxsize=1)
def get_secrets() -> Secrets:
    secrets = Secrets()
    if os.environ.get("WAJEEHA_KEYRING") == "1":
        import keyring
        for name in Secrets.model_fields:
            value = keyring.get_password("wajeeha", name)
            if value:
                setattr(secrets, name, value)
    return secrets


def ensure_runtime_dirs(config: AppConfig) -> None:
    """Create data/log/workspace directories referenced by config, if missing."""
    paths = [
        Path(config.memory.long_term.db_path).parent,
        Path(config.logging.log_dir),
        Path(config.agents.coding.workspace_root),
        Path(config.voice.reference_samples_dir),
        Path(config.voice.output_dir),
    ]
    if config.memory.semantic.enabled:
        paths.append(Path(config.memory.semantic.chroma_path))
    for p in paths:
        p.mkdir(parents=True, exist_ok=True)


os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")