---
name: images
description: Generate batches of project image assets from JSON manifests using Codex CLI child runs and the built-in imagegen skill. Use when the user asks for @images, $images, asset packs, multiple generated images, sprites, icons, transparent images, location art, variants, or project-bound image generation that should save files and machine-readable results into the current repo.
---

# Images

Use this skill to generate one or many project-bound raster image assets with a reproducible manifest/result contract. The backend is `codex exec` child runs that use the existing built-in `$imagegen` skill; do not call the OpenAI Images API directly from this skill.

## Workflow

1. Gather or create a JSON manifest for the requested assets.
2. Save the manifest in the project, usually under `tmp/images/` or `.codex-images/`.
3. Run the bundled wrapper:

```bash
python3 "$HOME/.codex/skills/images/scripts/images_batch.py" manifest.json --project-root "$PWD"
```

4. Use `--dry-run` first for new manifests or risky batches.
5. Use conservative parallelism: default `2`; use `3` for small batches if the user asks for faster generation.
6. Use `--resume` after quota, rate-limit, network, or child-run failures.
7. Report the result JSON path, final asset paths, failed assets, and the prompts used.

The wrapper writes child job files under `.codex-images/<run_id>/` and a merged result JSON under the manifest `output_dir` unless `--result` is provided.
If a child run exits successfully and the target image exists but the child forgot to write its per-job result JSON, the wrapper may synthesize a completed asset entry with a `warning` field. Treat this as a recoverable contract repair, then verify the saved image before reporting success.

## Manifest

Use JSON. See `references/manifest.md` for field details.

Minimal example:

```json
{
  "project": "sample-game",
  "output_dir": "assets/generated/images",
  "concurrency": 2,
  "shared": {
    "style": "cohesive stylized fantasy game art",
    "background": "transparent",
    "constraints": ["no text", "no watermark", "consistent lighting"]
  },
  "assets": [
    {
      "id": "crystal-cavern",
      "filename": "location-crystal-cavern.png",
      "prompt": "A magical crystal cavern location asset"
    }
  ]
}
```

Required fields:
- `output_dir`: project-relative output directory.
- `assets`: non-empty array.
- Each asset: `id`, `prompt`, and preferably `filename`.

Useful optional fields:
- Top-level `run_id`, `concurrency`, `quota_note`.
- `shared.style`, `shared.background`, `shared.asset_type`, `shared.size`, `shared.constraints`.
- Per-asset overrides for `style`, `background`, `asset_type`, `size`, `constraints`, and `notes`.

## Commands

Dry-run without image generation:

```bash
python3 "$HOME/.codex/skills/images/scripts/images_batch.py" tmp/images/manifest.json \
  --project-root "$PWD" \
  --dry-run
```

Generate with default concurrency:

```bash
python3 "$HOME/.codex/skills/images/scripts/images_batch.py" tmp/images/manifest.json \
  --project-root "$PWD"
```

Generate sequentially for easier debugging:

```bash
python3 "$HOME/.codex/skills/images/scripts/images_batch.py" tmp/images/manifest.json \
  --project-root "$PWD" \
  --concurrency 1
```

Resume a partial batch:

```bash
python3 "$HOME/.codex/skills/images/scripts/images_batch.py" tmp/images/manifest.json \
  --project-root "$PWD" \
  --result assets/generated/images/images-20260519T120000Z.results.json \
  --resume
```

## Result Contract

The merged result JSON has this shape:

```json
{
  "run_id": "images-20260519T120000Z",
  "status": "completed",
  "project": "sample-game",
  "backend": "codex-exec-imagegen",
  "assets": [
    {
      "id": "crystal-cavern",
      "status": "completed",
      "path": "/absolute/path/to/assets/generated/images/location-crystal-cavern.png",
      "prompt": "A magical crystal cavern location asset...",
      "backend": "codex-exec-imagegen",
      "error": null
    }
  ],
  "errors": []
}
```

Treat this JSON as the integration surface for other skills, including `$pdf`. Do not require downstream skills to inspect `.codex-images/` child job internals.
Completed entries may include a `warning` field when the parent wrapper repaired a missing or invalid child result after confirming that the target asset file exists.

## Guardrails

- Do not parse Codex final messages to discover output files.
- Do not scan the whole workspace to infer generated assets.
- Do not modify the system `$imagegen` skill.
- Do not invent quota checks. Codex CLI does not expose a reliable remaining ChatGPT Pro image quota endpoint.
- Stop and report structured errors when quota/rate limits or child runs fail; use `--resume` later.
- Do not overwrite user assets unless the manifest explicitly names that filename and the user expects replacement.
- Keep final assets project-local; generated project assets should not remain only under `$CODEX_HOME/generated_images`.

## When To Avoid This Skill

Use the system `$imagegen` skill directly for a single conversational preview image where no manifest, result JSON, or project file placement is needed.
