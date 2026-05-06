# yt-skill-forge

[中文](README.md) | [English](README.en.md)

Turn YouTube captions into searchable Codex Skills.

`yt-skill-forge` downloads YouTube subtitles, summarizes English captions into Chinese learning notes, groups related videos into one Skill, and exports the result into your local Codex skills folder. It is built for people who learn from long-form videos, courses, talks, tutorials, and playlists, then want an agent-ready knowledge base instead of loose transcripts.

![yt-skill-forge workbench](assets/screenshot-workbench.png)

## Purpose

Long-form videos often contain durable methods, frameworks, and expert judgment, but raw captions are only timeline text. They are hard to review, hard to search, and hard for an agent to reuse. `yt-skill-forge` turns video learning from scattered transcripts into structured, incrementally updated knowledge assets that Codex can call from your local Skills library.

It focuses on three outcomes:

- Clean, summarize, and index captions so linear video text becomes navigable knowledge.
- Keep videos from the same series, course, or domain inside one continuously growing Skill.
- Export the finished Skill into local Codex Skills so learning material can enter real workflows.

## Features

- Web workbench for managing local Skills.
- Incremental YouTube video ingestion by skill name.
- New videos with the same skill name are grouped into the same Skill.
- Re-adding the same video refreshes its captions and summary.
- English subtitle download by default, with selectable subtitle languages.
- Chinese learning summaries powered by OpenAI-compatible model APIs.
- Model configuration UI with masked API key handling.
- Skill name and display name renaming.
- Regenerate `SKILL.md` entry description from existing summaries with a steering prompt.
- Live file browser and markdown/text preview.
- Export to local Codex Skills with overwrite confirmation.
- CLI support for batch usage.

## Installation

Requirements:

- Python 3.10+
- `yt-dlp` access to YouTube
- An OpenAI-compatible API key if you want model-generated summaries

Clone and install:

```bash
git clone https://github.com/<your-account>/yt-skill-forge.git
cd yt-skill-forge
python -m pip install -e ".[dev]"
```

Create your local model config:

```bash
copy config\model.json.example config\model.json
```

Edit `config/model.json`:

```json
{
  "provider": "openai-compatible",
  "api_key": "PASTE_YOUR_API_KEY_HERE",
  "base_url": "https://api.openai.com/v1",
  "model": "gpt-5.5",
  "api_type": "chat_completions"
}
```

`config/model.json` is ignored by git.

## Start The Web Workbench

On Windows:

```bat
start.bat
```

Or run directly:

```bash
python -m youtube_skill_builder web --output-dir output --config config/model.json
```

Open:

```text
http://127.0.0.1:8000/
```

## Configure The Model

Click the gear button in the top-right corner.

![model config modal](assets/screenshot-config-modal.png)

The API key field is masked:

- Existing keys are not shown.
- Leaving the key blank preserves the current key.
- Filling a new key replaces the current key.
- Config is saved to `config/model.json`.

## Add Or Update Videos

In the left panel:

1. Enter a stable skill name, for example `game-design`.
2. Enter a display name, for example `游戏设计`.
3. Choose subtitle language.
4. Paste one or more YouTube URLs, one per line.
5. Click `开始添加 / 更新`.

Behavior:

- Same skill name + new video: adds the video to that Skill.
- Same skill name + same video: refreshes that video's captions and summary.
- Different skill name: creates or updates a different Skill.

Clicking a Skill in the left library automatically prefills the form with that Skill's name and display name, so you can keep adding videos to the same series without retyping.

## Browse Exported Files

The middle panel shows:

- Skill overview
- Video list
- File groups
- Searchable exported files

The right panel previews selected files without leaving the workbench.

Generated Skill structure:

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

## Regenerate The Skill Entry

Click `重生成入口描述` to regenerate the `SKILL.md` description from current summaries.

You can provide a steering prompt, for example:

```text
强调这是游戏关卡设计方法论技能，优先提炼可执行规则、适用边界和误用风险。
```

This only updates:

- `manifest.json`
- `SKILL.md`
- `agents/openai.yaml`

It does not re-download subtitles or rewrite video summaries.

## Export To Codex Skills

Click `导出到 Codex 技能`.

The app copies the current Skill to:

```text
~/.codex/skills/<skill-name>
```

If a Codex Skill with the same name already exists, the app asks for confirmation before replacing it.

## CLI Usage

Add or refresh videos from the command line:

```bash
python -m youtube_skill_builder add ^
  --skill-name game-design ^
  --title 游戏设计 ^
  --url "https://www.youtube.com/watch?v=VIDEO_ID" ^
  --lang en ^
  --config config/model.json
```

Multiple URLs:

```bash
python -m youtube_skill_builder add ^
  --skill-name game-design ^
  --title 游戏设计 ^
  --url "https://www.youtube.com/watch?v=VIDEO_1" ^
  --url "https://www.youtube.com/watch?v=VIDEO_2"
```
