from __future__ import annotations

import os
import json
from typing import Protocol

from youtube_skill_builder.config import ModelConfig, load_model_config


class Summarizer(Protocol):
    def summarize(self, title: str, url: str, cleaned_transcript: str) -> str:
        ...


CHINESE_ANALYSIS_INSTRUCTIONS = """你是一个为 Codex Skill 提炼知识的学习分析师。
输入是英文 YouTube 字幕。输出必须使用中文。

要求：
- 不要按字幕顺序流水账复述。
- 先判断视频真正要解决的问题、核心论点和适用边界。
- 抽取可迁移的方法论、决策规则、检查清单和误用风险。
- 如果字幕证据不足，明确写出不确定点，不要编造。
- 目标是让另一个 Agent 以后能用这份 Skill 做事，而不是让人回忆视频讲了什么。

固定输出结构：
## 核心论点
## 关键概念
## 方法论提炼
## 可写入 Skill 的规则
## 适用场景
## 误用风险
## 值得追溯的原字幕线索
"""


class OpenAISummarizer:
    def __init__(self, client=None, model: str | None = None):
        self.client = client or _default_openai_client()
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-5.4-mini")

    def summarize(self, title: str, url: str, cleaned_transcript: str) -> str:
        response = self.client.responses.create(
            model=self.model,
            instructions=CHINESE_ANALYSIS_INSTRUCTIONS,
            input="\n".join(
                [
                    f"视频标题：{title}",
                    f"视频链接：{url}",
                    "",
                    "英文字幕：",
                    cleaned_transcript,
                ]
            ),
        )
        body = response.output_text.strip()
        return f"# {title}\n\n- Source: {url}\n- Summary language: zh-Hans\n\n{repair_mojibake(body)}\n"


class ChatCompletionsSummarizer:
    def __init__(self, client=None, model: str | None = None):
        self.client = client or _default_openai_client()
        self.model = model or os.environ.get("OPENAI_MODEL", "gpt-5.5")

    def summarize(self, title: str, url: str, cleaned_transcript: str) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": CHINESE_ANALYSIS_INSTRUCTIONS},
                {
                    "role": "user",
                    "content": "\n".join(
                        [
                            f"视频标题：{title}",
                            f"视频链接：{url}",
                            "",
                            "英文字幕：",
                            cleaned_transcript,
                        ]
                    ),
                },
            ],
        )
        body = _chat_response_text(response)
        return f"# {title}\n\n- Source: {url}\n- Summary language: zh-Hans\n\n{repair_mojibake(body)}\n"


class FallbackSummarizer:
    def summarize(self, title: str, url: str, cleaned_transcript: str) -> str:
        excerpt = _first_words(cleaned_transcript, 160)
        return "\n".join(
            [
                f"# {title}",
                "",
                f"- Source: {url}",
                "- Summary language: zh-Hans",
                "- Mode: 离线摘要，未调用大模型；以下内容是基于字幕文本的保守分析骨架。",
                "",
                "## 核心论点",
                "",
                "- 该视频的核心论点需要通过大模型进一步提炼；当前仅保留字幕中最集中的信息线索。",
                f"- 字幕线索：{excerpt}" if excerpt else "- 没有可用字幕文本。",
                "",
                "## 关键概念",
                "",
                "- 从英文字幕中识别高频术语、工具名、框架名和反复出现的判断标准。",
                "",
                "## 方法论提炼",
                "",
                "- 先判断作者试图解决的问题，再抽取步骤；不要把演讲顺序当作方法论顺序。",
                "",
                "## 可写入 Skill 的规则",
                "",
                "- 将字幕中的建议改写为可执行规则：何时触发、先检查什么、输出什么证据。",
                "",
                "## 适用场景",
                "",
                "- 适用于需要从该视频学习概念、流程、判断标准或操作习惯的任务。",
                "",
                "## 误用风险",
                "",
                "- 离线摘要可能遗漏隐含论证关系；生成正式 Skill 前建议配置 OpenAI API 重新总结。",
                "",
                "## 值得追溯的原字幕线索",
                "",
                f"- {excerpt}" if excerpt else "- 无。",
            ]
        )


def _first_words(text: str, limit: int) -> str:
    words = text.split()
    if len(words) <= limit:
        return " ".join(words)
    return " ".join(words[:limit]) + "..."


def create_default_summarizer(
    config: ModelConfig | None = None,
    client=None,
) -> Summarizer:
    model_config = config or load_model_config()
    if model_config.enabled:
        model_client = client or _openai_client_from_config(model_config)
        if model_config.api_type == "chat_completions":
            return ChatCompletionsSummarizer(
                client=model_client,
                model=model_config.model,
            )
        return OpenAISummarizer(client=model_client, model=model_config.model)
    return FallbackSummarizer()


def _default_openai_client():
    from openai import OpenAI

    return OpenAI()


def _openai_client_from_config(config: ModelConfig):
    from openai import OpenAI

    return OpenAI(api_key=config.api_key, base_url=config.base_url)


def _chat_response_text(response) -> str:
    if isinstance(response, str):
        return _string_response_text(response)
    if isinstance(response, dict):
        choices = response.get("choices") or []
        if choices:
            message = choices[0].get("message") or {}
            content = message.get("content")
            if content:
                return str(content).strip()
    choices = getattr(response, "choices", None)
    if choices:
        message = getattr(choices[0], "message", None)
        content = getattr(message, "content", None)
        if content:
            return str(content).strip()
    output_text = getattr(response, "output_text", None)
    if output_text:
        return str(output_text).strip()
    return str(response).strip()


def _string_response_text(response: str) -> str:
    text = response.strip()
    if not text.startswith("data:"):
        return text

    chunks: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("data:"):
            continue
        payload = line.removeprefix("data:").strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            data = json.loads(payload)
        except json.JSONDecodeError:
            continue
        choices = data.get("choices") or []
        if not choices:
            continue
        delta = choices[0].get("delta") or {}
        content = delta.get("content")
        if content:
            chunks.append(str(content))

    return "".join(chunks).strip() or text


def repair_mojibake(text: str) -> str:
    markers = ("鏍", "绾", "璁", "鐨", "涓", "鎴", "瑙", "鍏", "閫")
    marker_count = sum(text.count(marker) for marker in markers)
    if marker_count < 2:
        return text
    try:
        repaired = text.encode("cp936").decode("utf-8")
    except UnicodeError:
        return text
    if repaired.count("�") > text.count("�"):
        return text
    return repaired
