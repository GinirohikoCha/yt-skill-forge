from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_CONFIG_PATH = Path("config") / "model.json"


@dataclass(frozen=True)
class ModelConfig:
    provider: str
    api_key: str
    base_url: str
    model: str
    api_type: str

    @property
    def enabled(self) -> bool:
        return bool(self.api_key.strip())


def load_model_config(path: Path | str = DEFAULT_CONFIG_PATH) -> ModelConfig:
    config_path = Path(path)
    if config_path.exists():
        raw = json.loads(config_path.read_text(encoding="utf-8"))
        return ModelConfig(
            provider=str(raw.get("provider") or "openai-compatible"),
            api_key=str(raw.get("api_key") or ""),
            base_url=str(raw.get("base_url") or "https://api.openai.com/v1"),
            model=str(raw.get("model") or "gpt-5.5"),
            api_type=str(raw.get("api_type") or "chat_completions"),
        )

    return ModelConfig(
        provider=os.environ.get("MODEL_PROVIDER", "openai"),
        api_key=os.environ.get("OPENAI_API_KEY", ""),
        base_url=os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
        model=os.environ.get("OPENAI_MODEL", "gpt-5.5"),
        api_type=os.environ.get("OPENAI_API_TYPE", "responses"),
    )


def save_model_config(path: Path | str, values: dict[str, str]) -> ModelConfig:
    target = Path(path)
    existing_key = ""
    if target.exists():
        try:
            existing_key = str(json.loads(target.read_text(encoding="utf-8")).get("api_key") or "")
        except json.JSONDecodeError:
            existing_key = ""
    api_key = str(values.get("api_key") or "").strip() or existing_key
    config = ModelConfig(
        provider=str(values.get("provider") or "openai-compatible").strip(),
        api_key=api_key,
        base_url=str(values.get("base_url") or "https://api.openai.com/v1").strip(),
        model=str(values.get("model") or "gpt-5.5").strip(),
        api_type=str(values.get("api_type") or "chat_completions").strip(),
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(
        {
            "provider": config.provider,
            "api_key": config.api_key,
            "base_url": config.base_url,
            "model": config.model,
            "api_type": config.api_type,
        },
        ensure_ascii=False,
        indent=2,
    )
    target.write_text(text + "\n", encoding="utf-8", newline="\n")
    return config
