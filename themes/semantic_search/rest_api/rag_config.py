"""Centralised RAG configuration loaded from a YAML resource.

A single resource file (``resources/rag_config.yaml``) holds the RAG system
prompt and the remote-model catalog. It is loaded once via ``pydantic-settings``
(YAML source + ``RAG_*`` env overrides) and validated against the schema below.

No secrets live here: remote models reference the *name* of the env var holding
their API key (``api_key_env``), never the key itself. Loading degrades
gracefully — a missing file, invalid YAML, or schema error logs a warning and
yields an empty config so the API keeps serving with ``rag.py`` fallbacks.
"""
import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import List, Tuple, Type

from pydantic import BaseModel
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
    YamlConfigSettingsSource,
)

logger = logging.getLogger(__name__)

# Absolute default → robust regardless of CWD.
_DEFAULT_CONFIG_PATH = str(
    Path(__file__).resolve().parent.parent / "resources" / "rag_config.yaml"
)


def _config_path() -> str:
    """RAG config file path; ``RAG_CONFIG_PATH`` overrides the default.

    Read at instantiation time (not import) so the override applies after the
    ``get_rag_config`` cache is cleared (e.g. in tests).
    """
    return os.environ.get("RAG_CONFIG_PATH", _DEFAULT_CONFIG_PATH)


class RemoteModel(BaseModel):
    """One remote LLM entry of the RAG dropdown (no secret — key by env name)."""
    id: str
    label: str
    provider: str
    base_url: str
    model: str
    api_key_env: str


class ModelProfile(BaseModel):
    """Per-model behaviour override for ANY backend (local Ollama/llama.cpp/vLLM
    **or** a remote API), matched by a glob on the resolved model name (e.g.
    ``*gemma*``, ``*claude-opus-4-8*``); first match wins.

    ``merge_system`` folds the system prompt into the first user turn instead of
    sending a separate ``role: system`` message — required by chat templates with
    no system role (Gemma family).

    ``rearticulate_guard`` appends a short anti-hallucination reminder at the END
    of the user turn (lost-in-the-middle), for system-folded models — folded by
    the app (Gemma) or server-side (Mistral). Independent of ``merge_system``.

    ``send_sampling_params`` controls whether sampling params (``temperature``)
    are sent to ``chat.completions.create``. Set ``false`` for models that reject
    them (recent Anthropic models return HTTP 400 on ``temperature``)."""
    pattern: str
    merge_system: bool = False
    rearticulate_guard: bool = False
    send_sampling_params: bool = True


class RagConfig(BaseSettings):
    """RAG config: system prompt + remote-model catalog (YAML + ``RAG_*`` env)."""
    system_prompt: str = ""
    remote_models: List[RemoteModel] = []
    model_profiles: List[ModelProfile] = []

    model_config = SettingsConfigDict(
        env_prefix="RAG_",
        extra="ignore",
    )

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: Type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> Tuple[PydanticBaseSettingsSource, ...]:
        # Env (RAG_*) overrides the YAML file; YAML is the source of truth.
        return (
            init_settings,
            env_settings,
            YamlConfigSettingsSource(settings_cls, yaml_file=_config_path()),
            file_secret_settings,
        )


@lru_cache
def get_rag_config() -> RagConfig:
    """Instantiate the config once; any load/validation error → empty config."""
    try:
        return RagConfig()
    except Exception as exc:  # noqa: BLE001 - degrade gracefully, never 500
        logger.warning(
            "RAG config unreadable at %s (%s); using empty config (fallbacks apply)",
            _config_path(), exc,
        )
        return RagConfig.model_construct(system_prompt="", remote_models=[], model_profiles=[])
