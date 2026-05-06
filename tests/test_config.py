from pathlib import Path

from youtube_skill_builder.config import load_model_config, save_model_config


def test_load_model_config_reads_generic_model_json(tmp_path: Path):
    config_path = tmp_path / "model.json"
    config_path.write_text(
        """{
  "provider": "openai-compatible",
  "api_key": "test-key",
  "base_url": "https://api.example.com/v1",
  "model": "gpt-5.5",
  "api_type": "chat_completions"
}
""",
        encoding="utf-8",
    )

    config = load_model_config(config_path)

    assert config.provider == "openai-compatible"
    assert config.api_key == "test-key"
    assert config.base_url == "https://api.example.com/v1"
    assert config.model == "gpt-5.5"
    assert config.api_type == "chat_completions"


def test_load_model_config_returns_disabled_when_key_is_blank(tmp_path: Path):
    config_path = tmp_path / "model.json"
    config_path.write_text(
        """{
  "provider": "openai-compatible",
  "api_key": "",
  "base_url": "https://api.example.com/v1",
  "model": "gpt-5.5",
  "api_type": "chat_completions"
}
""",
        encoding="utf-8",
    )

    config = load_model_config(config_path)

    assert not config.enabled


def test_save_model_config_writes_generic_config_without_bom(tmp_path: Path):
    config_path = tmp_path / "model.json"

    save_model_config(
        config_path,
        {
            "provider": "openai-compatible",
            "api_key": "secret-key",
            "base_url": "https://api.example.com/v1",
            "model": "gpt-5.5",
            "api_type": "chat_completions",
        },
    )

    data = config_path.read_bytes()
    assert not data.startswith(b"\xef\xbb\xbf")
    text = data.decode("utf-8")
    assert '"provider": "openai-compatible"' in text
    assert '"api_key": "secret-key"' in text


def test_save_model_config_preserves_existing_key_when_blank(tmp_path: Path):
    config_path = tmp_path / "model.json"
    config_path.write_text(
        """{
  "provider": "custom",
  "api_key": "keep-me",
  "base_url": "https://api.example.com/v1",
  "model": "old-model",
  "api_type": "chat_completions"
}
""",
        encoding="utf-8",
    )

    save_model_config(
        config_path,
        {
            "provider": "custom",
            "api_key": "",
            "base_url": "https://api.example.com/v1",
            "model": "new-model",
            "api_type": "chat_completions",
        },
    )

    text = config_path.read_text(encoding="utf-8")
    assert '"api_key": "keep-me"' in text
    assert '"model": "new-model"' in text
