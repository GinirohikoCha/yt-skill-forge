# yt-skill-forge

[中文](README.md) | [English](README.en.md)

把 YouTube 字幕锻造成可检索、可导览、可导出到 Codex 的本地 Skill。

`yt-skill-forge` 会下载 YouTube 字幕，将英文字幕总结成中文学习笔记，把同一系列或同一领域的视频归档到一个 Skill 中，并提供网页工作台来管理、预览、重命名、重新生成入口描述和导出到本地 Codex Skills。

![yt-skill-forge 工作台](assets/screenshot-workbench.png)

## 项目目的

长视频里往往沉淀着系统性的经验、方法和判断框架，但原始字幕只是时间线文本，既不适合复习，也不适合交给 Agent 长期复用。`yt-skill-forge` 的目标是把视频学习从“看完即散”的材料，转化为结构化、可持续更新、可被 Codex 调用的个人知识资产。

它关注三件事：

- 将字幕清洗、总结和索引，让内容从线性文本变成可导航的知识结构。
- 将同一系列、同一课程或同一领域的视频持续归档到同一个 Skill 中，支持逐步积累。
- 将整理后的 Skill 一键导出到本地 Codex Skills，让学习内容进入真实工作流。

## 核心功能

- 网页工作台管理本地 Skill。
- 支持按技能名增量添加 YouTube 视频。
- 同名不同视频会归入同一 Skill。
- 同名同视频会刷新该视频内容。
- 默认下载英文字幕，并总结成中文内容。
- 字幕语言可选。
- 支持 OpenAI-compatible 模型 API。
- 右上角齿轮弹窗配置模型，不在页面常驻显示。
- API Key 不回显完整内容，留空保存会保留旧 key。
- 支持技能名、技能显示名重命名。
- 可基于当前视频总结重新生成 `SKILL.md` 入口描述。
- 支持填写提示词，引导入口描述往正确方向生成。
- 文件分组浏览和实时预览。
- 一键导出到本地 Codex Skills，同名时会确认覆盖。
- 提供 CLI 批量添加能力。

## 安装

要求：

- Python 3.10+
- 可访问 YouTube 字幕下载
- 如果需要模型总结，需要 OpenAI-compatible API Key

安装：

```bash
git clone https://github.com/<your-account>/yt-skill-forge.git
cd yt-skill-forge
python -m pip install -e ".[dev]"
```

创建本地模型配置：

```bat
copy config\model.json.example config\model.json
```

编辑 `config/model.json`：

```json
{
  "provider": "openai-compatible",
  "api_key": "PASTE_YOUR_API_KEY_HERE",
  "base_url": "https://api.openai.com/v1",
  "model": "gpt-5.5",
  "api_type": "chat_completions"
}
```

`config/model.json` 已加入 `.gitignore`，不会被提交。

## 启动网页工作台

Windows：

```bat
start.bat
```

或者直接运行：

```bash
python -m youtube_skill_builder web --output-dir output --config config/model.json
```

打开：

```text
http://127.0.0.1:8000/
```

## 配置模型

点击右上角齿轮按钮打开模型配置弹窗。

![模型配置弹窗](assets/screenshot-config-modal.png)

说明：

- API Key 不会完整显示。
- 留空保存会保留现有 key。
- 填写新 key 才会替换旧 key。
- 配置写入本地 `config/model.json`。

## 添加或更新视频

左侧表单填写：

1. 技能名，例如 `game-design`。
2. 技能显示名 / 系列名，例如 `游戏设计`。
3. 字幕语言。
4. YouTube 链接，每行一个。
5. 点击 `开始添加 / 更新`。

规则：

- 同一技能名 + 新视频：加入当前 Skill。
- 同一技能名 + 同一视频：刷新该视频字幕和总结。
- 不同技能名：创建或更新另一个 Skill。

点击左侧某个技能库时，表单会自动回填该 Skill 的技能名和显示名，方便继续追加同系列视频。

## 浏览导出的文件

中间区域显示：

- 当前 Skill 概览
- 视频列表
- 文件分组
- 文件搜索

右侧区域可以实时预览导出的 Markdown、字幕、manifest 和脚本。

生成结构：

```text
output/<skill-name>/
  SKILL.md
  manifest.json
  agents/openai.yaml
  references/index.md
  references/videos/*.md
  transcripts/*.cleaned.txt
  transcripts/*.vtt
  scripts/search.py
```

## 重新生成 Skill 入口描述

点击 `重生成入口描述`，可以基于当前总结重新生成 `SKILL.md` 的入口描述。

可以提供提示词，例如：

```text
强调这是游戏关卡设计方法论技能，优先提炼可执行规则、适用边界和误用风险。
```

该操作只更新：

- `manifest.json`
- `SKILL.md`
- `agents/openai.yaml`

不会重新下载字幕，也不会重写视频总结。

## 导出到 Codex Skills

点击 `导出到 Codex 技能`。

默认复制到：

```text
~/.codex/skills/<skill-name>
```

如果 Codex 已经存在同名 Skill，会弹出确认。确认后会先清空原目录，再复制当前工作台版本。

## CLI 用法

添加或刷新单个视频：

```bash
python -m youtube_skill_builder add ^
  --skill-name game-design ^
  --title 游戏设计 ^
  --url "https://www.youtube.com/watch?v=VIDEO_ID" ^
  --lang en ^
  --config config/model.json
```

多个视频：

```bash
python -m youtube_skill_builder add ^
  --skill-name game-design ^
  --title 游戏设计 ^
  --url "https://www.youtube.com/watch?v=VIDEO_1" ^
  --url "https://www.youtube.com/watch?v=VIDEO_2"
```

