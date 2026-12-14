"""Load YAML, then .env, then real environment variables. Environment wins."""

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from feedback_agent.domain.enums import IsolationRoute, KrispBackend, VoicePipelineMode

_REPO_ROOT = Path(__file__).resolve().parents[3]


class AppConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    host: str = "127.0.0.1"
    port: int = Field(default=7865, ge=1, le=65535)
    sqlite_path: Path = Path("data/feedback.db")
    default_route: IsolationRoute = IsolationRoute.KRISP_SPLIT_PATH
    default_pipeline: VoicePipelineMode = VoicePipelineMode.MODULAR
    krisp_backend: KrispBackend = KrispBackend.DETERMINISTIC
    demo_pace_ms: int = Field(default=280, ge=0, le=10_000)
    openai_api_key: SecretStr | None = None
    krisp_api_key: SecretStr | None = None
    krisp_viva_api_key: SecretStr | None = None
    krisp_viva_model_path: str = ""
    krisp_cloud_model: str = "VIVA-tel"
    krisp_suppression_level: float = 100.0
    stt_model: str = "gpt-4o-mini-transcribe"
    llm_model: str = "gpt-4o-mini"
    tts_model: str = "gpt-realtime-2.1-mini"
    tts_voice: str = "marin"
    realtime_model: str = "gpt-realtime-2.1"
    require_live: bool = False
    container_network: bool = False
    cors_origins: tuple[str, ...] = ()
    demo_rate_limit: int = Field(default=30, ge=0, le=10_000)
    offer_rate_limit: int = Field(default=20, ge=0, le=10_000)
    rate_window_seconds: float = Field(default=60.0, gt=0, le=3600)

    def secret(self, value: SecretStr | None) -> str:
        if value is None:
            return ""
        return value.get_secret_value()

    @property
    def openai_configured(self) -> bool:
        return bool(self.secret(self.openai_api_key))

    @property
    def krisp_cloud_configured(self) -> bool:
        return bool(self.secret(self.krisp_api_key))

    @property
    def krisp_viva_configured(self) -> bool:
        return bool(self.krisp_viva_model_path.strip())


def load_config(path: Path | None = None) -> AppConfig:
    """Env vars already set in the process override both the YAML file and `.env`."""
    load_dotenv(override=False)
    raw = _read_yaml(path or _default_yaml())
    server = _section(raw, "server")
    storage = _section(raw, "storage")
    demo = _section(raw, "demo")
    isolation = _section(raw, "isolation")
    pipeline = _section(raw, "pipeline")
    host = _env("HOST", str(server.get("host", "127.0.0.1")))
    return AppConfig(
        host=host,
        container_network=host == "0.0.0.0" and _env("FEEDBACK_AGENT_CONTAINER", "") == "1",
        port=int(_env("PORT", str(server.get("port", 7865)))),
        sqlite_path=Path(_env("SQLITE_PATH", str(storage.get("sqlite_path", "data/feedback.db")))),
        default_route=IsolationRoute(
            _env("ISOLATION_ROUTE", str(isolation.get("default_route", "krisp_split_path")))
        ),
        default_pipeline=VoicePipelineMode(
            _env("PIPELINE_MODE", str(pipeline.get("default_mode", "modular")))
        ),
        krisp_backend=KrispBackend(
            _env("KRISP_BACKEND", str(isolation.get("krisp_backend", "deterministic")))
        ),
        demo_pace_ms=int(_env("DEMO_PACE_MS", str(demo.get("pace_ms", 280)))),
        openai_api_key=_secret("OPENAI_API_KEY"),
        krisp_api_key=_secret("KRISP_API_KEY"),
        krisp_viva_api_key=_secret("KRISP_VIVA_API_KEY"),
        krisp_viva_model_path=_env("KRISP_VIVA_FILTER_MODEL_PATH", ""),
        krisp_cloud_model=str(isolation.get("cloud_model", "VIVA-tel")),
        krisp_suppression_level=float(str(isolation.get("suppression_level", 100))),
        stt_model=_env(
            "OPENAI_STT_MODEL", str(pipeline.get("stt_model", "gpt-4o-mini-transcribe"))
        ),
        llm_model=_env("OPENAI_LLM_MODEL", str(pipeline.get("llm_model", "gpt-4o-mini"))),
        tts_model=_env("OPENAI_TTS_MODEL", str(pipeline.get("tts_model", "gpt-realtime-2.1-mini"))),
        tts_voice=_env("OPENAI_TTS_VOICE", str(pipeline.get("tts_voice", "marin"))),
        realtime_model=_env(
            "OPENAI_REALTIME_MODEL", str(pipeline.get("realtime_model", "gpt-realtime-2.1"))
        ),
        require_live=_env("FEEDBACK_AGENT_REQUIRE_LIVE", "").lower() in {"1", "true", "yes"},
        cors_origins=_origins(_env("FEEDBACK_AGENT_CORS_ORIGINS", "")),
        demo_rate_limit=int(_env("FEEDBACK_AGENT_DEMO_RATE_LIMIT", "30")),
        offer_rate_limit=int(_env("FEEDBACK_AGENT_OFFER_RATE_LIMIT", "20")),
        rate_window_seconds=float(_env("FEEDBACK_AGENT_RATE_WINDOW_SECONDS", "60")),
    )


def _default_yaml() -> Path:
    for candidate in (
        Path.cwd() / "configs" / "default.yaml",
        _REPO_ROOT / "configs" / "default.yaml",
    ):
        if candidate.is_file():
            return candidate
    return _REPO_ROOT / "configs" / "default.yaml"


def _read_yaml(path: Path) -> dict[str, object]:
    if not path.is_file():
        return {}
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ValueError("config file must be a mapping")
    return loaded


def _section(raw: dict[str, object], name: str) -> dict[str, object]:
    value = raw.get(name, {})
    if not isinstance(value, dict):
        raise ValueError(f"config section {name} must be a mapping")
    return value


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    if value is None or value == "":
        return default
    return value


def _origins(value: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in value.split(",") if item.strip())


def _secret(name: str) -> SecretStr | None:
    value = os.environ.get(name, "").strip()
    if not value:
        return None
    return SecretStr(value)
