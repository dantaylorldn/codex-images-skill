# Images Manifest Reference

Use this reference when creating or reviewing a `$images` batch manifest.

## Top-Level Fields

- `project` optional string. Human-readable project name.
- `run_id` optional string. Stable run id for repeatable output/result naming.
- `output_dir` required string. Project-relative directory for final assets and the default result JSON.
- `concurrency` optional integer. Default `2`; keep at `2` or `3` unless the user accepts rate-limit risk.
- `quota_note` optional string. Manual note only; this skill cannot query remaining ChatGPT Pro image quota.
- `shared` optional object. Defaults applied to every asset.
- `assets` required array. One entry per requested image.

## Shared And Per-Asset Fields

These fields can appear in `shared` or on an individual asset. Asset fields override or extend shared values.

- `style`: visual style, rendering approach, or brand/game art direction.
- `background`: use `transparent` for alpha assets, or describe a scene/backdrop.
- `asset_type`: icon, sprite, location, hero image, item card art, texture, etc.
- `size`: intended aspect ratio or output use.
- `constraints`: string or array of strings such as `no text`, `no watermark`, `consistent lighting`.
- `notes`: extra per-asset guidance.

## Asset Fields

- `id` required string. Stable unique id used in result tracking and resume.
- `filename` recommended string. Project-relative filename under `output_dir`; defaults to `<id>.png`.
- `prompt` required string. Main image request for this asset.

## Example

```json
{
  "project": "sample-game",
  "run_id": "sample-icons-v1",
  "output_dir": "assets/generated/images",
  "concurrency": 2,
  "quota_note": "Manual tracking only; Codex cannot read remaining image quota.",
  "shared": {
    "asset_type": "transparent game item icon",
    "style": "polished tactile mobile-game icon, readable at 64px",
    "background": "transparent",
    "constraints": ["no text", "no watermark", "consistent 3/4 view", "generous padding"]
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

## Result Consumption

Other skills should read only the merged result JSON. A completed asset has `status: "completed"` and an absolute `path`. Failed assets have `status: "failed"` and an `error` string.
