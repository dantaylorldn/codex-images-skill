# Codex Images Skill

Batch image asset generation for Codex projects.

This skill is for the moment when you are building an app, game, deck, landing page, prototype, or design system and you do not want to ask for assets one by one. Give Codex a JSON manifest, describe the shared style once, list the assets you need, and let Codex run each image as its own job.

It is especially useful for:

- Game item icons, location art, sprites, cards, badges, and UI art.
- App and website image packs where every asset should share a style.
- Transparent PNG/WebP assets for project repos.
- Parallel generation with structured results instead of a messy chat transcript.
- Recoverable long batches where some jobs may hit quota, rate limits, or model failures.

The core idea: **treat image generation like a build step**. The manifest is the input. Project-local image files and a result JSON are the output.

## What It Does

- Reads a JSON manifest of requested image assets.
- Creates one isolated `codex exec` child job per asset.
- Uses Codex's built-in image generation workflow inside each child run.
- Saves generated assets into your current project.
- Writes a machine-readable result JSON with paths, prompts, statuses, and errors.
- Supports dry runs, conservative parallelism, and resume.

This is intentionally not a direct Images API client. It is an orchestration skill for Codex environments that already support image generation.

## Requirements

- Codex CLI available as `codex`.
- Python 3.10+ available as `python3`.
- A Codex environment with image generation enabled.
- The built-in `imagegen` skill available to Codex.

No Python package dependencies are required by the batch runner.

## Install

Clone this repository into your Codex skills directory:

```bash
mkdir -p "${CODEX_HOME:-$HOME/.codex}/skills"
git clone https://github.com/<owner>/codex-images-skill.git "${CODEX_HOME:-$HOME/.codex}/skills/images"
```

Restart Codex or start a new Codex session so the skill metadata is loaded.

## Install Prompt For An Agent

Give this to any Codex agent:

```text
Install the Codex Images skill from https://github.com/<owner>/codex-images-skill.

Clone it into ${CODEX_HOME:-$HOME/.codex}/skills/images, replacing that folder only if it is already this same images skill or after making a backup. Then validate the skill if the local skill validator is available. Do not modify any project code.
```

## Quick Start

Create a manifest:

```json
{
  "project": "sample-game",
  "output_dir": "assets/generated/images",
  "concurrency": 2,
  "shared": {
    "asset_type": "transparent game item icon",
    "style": "polished tactile mobile-game icon, readable at 64px",
    "background": "transparent",
    "constraints": ["no text", "no watermark", "consistent lighting", "generous padding"]
  },
  "assets": [
    {
      "id": "gold-claw",
      "filename": "icon-gold-claw.png",
      "prompt": "A shiny golden arcade claw with rounded edges"
    },
    {
      "id": "gem-token",
      "filename": "icon-gem-token.png",
      "prompt": "A faceted teal gem token with a subtle inner glow"
    }
  ]
}
```

Run a dry run first:

```bash
python3 "${CODEX_HOME:-$HOME/.codex}/skills/images/scripts/images_batch.py" tmp/images/manifest.json \
  --project-root "$PWD" \
  --dry-run
```

Generate assets:

```bash
python3 "${CODEX_HOME:-$HOME/.codex}/skills/images/scripts/images_batch.py" tmp/images/manifest.json \
  --project-root "$PWD"
```

Resume a partial run:

```bash
python3 "${CODEX_HOME:-$HOME/.codex}/skills/images/scripts/images_batch.py" tmp/images/manifest.json \
  --project-root "$PWD" \
  --result assets/generated/images/<run-id>.results.json \
  --resume
```

## Manifest Shape

```json
{
  "project": "sample-project",
  "run_id": "optional-stable-run-id",
  "output_dir": "assets/generated/images",
  "concurrency": 2,
  "quota_note": "Optional manual note; Codex does not expose remaining image quota.",
  "shared": {
    "style": "shared art direction",
    "background": "transparent",
    "asset_type": "icon",
    "size": "square",
    "constraints": ["no text", "no watermark"]
  },
  "assets": [
    {
      "id": "asset-id",
      "filename": "asset-file.png",
      "prompt": "The image to generate",
      "notes": "Optional per-asset guidance"
    }
  ]
}
```

See [references/manifest.md](references/manifest.md) for the full reference.

## Result Shape

The runner writes a merged result JSON:

```json
{
  "run_id": "images-20260527T120000Z",
  "status": "completed",
  "project": "sample-project",
  "backend": "codex-exec-imagegen",
  "assets": [
    {
      "id": "asset-id",
      "status": "completed",
      "path": "/absolute/path/to/assets/generated/images/asset-file.png",
      "prompt": "The final prompt used",
      "backend": "codex-exec-imagegen",
      "error": null
    }
  ],
  "errors": []
}
```

Downstream tools can read that JSON instead of scraping chat output.

## Design Notes

Codex CLI is an agent interface, not a stable image API. This skill avoids fragile terminal parsing by requiring every child job to write a structured result file. That makes batches resumable, debuggable, and useful for other automation.

The default concurrency is intentionally conservative. Image generation may hit quota or rate limits, and parallel child agents can produce noisy failures if pushed too hard. Start with `2`; use `3` for small batches when you are comfortable with the risk.

## License

MIT. See [LICENSE](LICENSE).
