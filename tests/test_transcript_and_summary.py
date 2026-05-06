from pathlib import Path

from youtube_skill_builder.config import ModelConfig
from youtube_skill_builder.summarizer import (
    ChatCompletionsSummarizer,
    FallbackSummarizer,
    OpenAISummarizer,
    create_default_summarizer,
    repair_mojibake,
)
from youtube_skill_builder.transcript import clean_vtt_text


def test_clean_vtt_text_removes_cues_headers_and_duplicate_lines():
    raw = """WEBVTT

00:00:00.000 --> 00:00:02.000
Hello <c>world</c>

00:00:02.000 --> 00:00:04.000
Hello world

00:00:04.000 --> 00:00:06.000
Next idea
"""

    assert clean_vtt_text(raw) == "Hello world\nNext idea"


def test_fallback_summarizer_writes_chinese_analysis_sections():
    summary = FallbackSummarizer().summarize(
        title="Agent Basics",
        url="https://youtu.be/abc123XYZ09",
        cleaned_transcript="Agents use tools. They observe, plan, and act.",
    )

    assert "# Agent Basics" in summary
    assert "## 核心论点" in summary
    assert "## 方法论提炼" in summary
    assert "## 可写入 Skill 的规则" in summary
    assert "离线摘要" in summary


class FakeResponses:
    def __init__(self):
        self.request = None

    def create(self, **kwargs):
        self.request = kwargs
        return type("Response", (), {"output_text": "## 核心论点\n\n- 抓住了真正的问题。"})


class FakeClient:
    def __init__(self):
        self.responses = FakeResponses()


def test_openai_summarizer_requests_chinese_non_chronological_analysis():
    client = FakeClient()
    summary = OpenAISummarizer(client=client, model="gpt-test").summarize(
        title="Agent Basics",
        url="https://youtu.be/abc123XYZ09",
        cleaned_transcript="Agents use tools. They observe, plan, and act.",
    )

    request = client.responses.request

    assert summary.startswith("# Agent Basics")
    assert "## 核心论点" in summary
    assert request["model"] == "gpt-test"
    assert "中文" in request["instructions"]
    assert "不要按字幕顺序流水账复述" in request["instructions"]
    assert "Agents use tools" in request["input"]


class FakeChatCompletions:
    def __init__(self):
        self.request = None

    def create(self, **kwargs):
        self.request = kwargs
        message = type("Message", (), {"content": "## 核心论点\n\n- 模型总结。"})
        choice = type("Choice", (), {"message": message})
        return type("Response", (), {"choices": [choice]})


class FakeStringChatCompletions:
    def __init__(self):
        self.request = None

    def create(self, **kwargs):
        self.request = kwargs
        return "## 核心论点\n\n- 模型直接返回字符串。"


class FakeSseChatCompletions:
    def create(self, **kwargs):
        return '\n'.join(
            [
                'data: {"choices":[{"delta":{"content":"## 核心"}}]}',
                'data: {"choices":[{"delta":{"content":"论点\\\\n\\\\n"}}]}',
                'data: {"choices":[{"delta":{"content":"- SSE 正文"}}]}',
                'data: [DONE]',
            ]
        )


class FakeChatClient:
    def __init__(self):
        chat = type("Chat", (), {})()
        chat.completions = FakeChatCompletions()
        self.chat = chat


class FakeStringChatClient:
    def __init__(self):
        chat = type("Chat", (), {})()
        chat.completions = FakeStringChatCompletions()
        self.chat = chat


class FakeSseChatClient:
    def __init__(self):
        chat = type("Chat", (), {})()
        chat.completions = FakeSseChatCompletions()
        self.chat = chat


def test_chat_completions_summarizer_uses_configured_model():
    client = FakeChatClient()

    summary = ChatCompletionsSummarizer(client=client, model="gpt-5.5").summarize(
        title="Agent Basics",
        url="https://youtu.be/abc123XYZ09",
        cleaned_transcript="Agents use tools.",
    )

    request = client.chat.completions.request

    assert "模型总结" in summary
    assert request["model"] == "gpt-5.5"
    assert request["messages"][0]["role"] == "system"
    assert "不要按字幕顺序流水账复述" in request["messages"][0]["content"]
    assert "Agents use tools." in request["messages"][1]["content"]


def test_chat_completions_summarizer_accepts_string_response():
    summary = ChatCompletionsSummarizer(
        client=FakeStringChatClient(),
        model="gpt-5.5",
    ).summarize(
        title="Agent Basics",
        url="https://youtu.be/abc123XYZ09",
        cleaned_transcript="Agents use tools.",
    )

    assert "模型直接返回字符串" in summary


def test_chat_completions_summarizer_parses_sse_string_response():
    summary = ChatCompletionsSummarizer(
        client=FakeSseChatClient(),
        model="gpt-5.5",
    ).summarize(
        title="Agent Basics",
        url="https://youtu.be/abc123XYZ09",
        cleaned_transcript="Agents use tools.",
    )

    assert "data:" not in summary
    assert "## 核心论点" in summary
    assert "SSE 正文" in summary


def test_repair_mojibake_restores_common_utf8_misdecode():
    broken = "## 鏍稿績璁虹偣"

    assert repair_mojibake(broken) == "## 核心论点"


def test_create_default_summarizer_prefers_generic_model_config(tmp_path: Path):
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

    summarizer = create_default_summarizer(
        config=ModelConfig(
            provider="openai-compatible",
            api_key="test-key",
            base_url="https://api.example.com/v1",
            model="gpt-5.5",
            api_type="chat_completions",
        ),
        client=FakeChatClient(),
    )

    assert isinstance(summarizer, ChatCompletionsSummarizer)
