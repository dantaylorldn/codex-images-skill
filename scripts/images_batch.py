#!/usr/bin/env python3
"""Run Codex CLI image-generation jobs from a JSON manifest.

This script deliberately treats `codex exec` as an agent backend, not as a
stable image API. Each child run receives a strict job contract and must write a
machine-readable result file. The parent process merges those job results into a
single batch result JSON and can resume incomplete batches.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


BACKEND = "codex-exec-imagegen"
DEFAULT_CONCURRENCY = 2
MAX_DEFAULT_CONCURRENCY = 3


class ManifestError(ValueError):
    """Raised when a manifest is invalid."""


@dataclass(frozen=True)
class Job:
    asset: dict[str, Any]
    prompt: str
    output_path: Path
    job_dir: Path
    job_file: Path
    result_file: Path
    stdout_file: Path
    stderr_file: Path


def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def slugify(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9._-]+", "-", value)
    value = re.sub(r"-{2,}", "-", value).strip("-._")
    return value or "asset"


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise ManifestError(f"Manifest not found: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ManifestError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ManifestError("Manifest root must be a JSON object.")
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, sort_keys=False)
        handle.write("\n")
    tmp_path.replace(path)


def ensure_relative_path(raw_path: str, field_name: str) -> Path:
    if not raw_path or not isinstance(raw_path, str):
        raise ManifestError(f"{field_name} must be a non-empty string.")
    path = Path(raw_path)
    if path.is_absolute():
        raise ManifestError(f"{field_name} must be project-relative: {raw_path}")
    if any(part == ".." for part in path.parts):
        raise ManifestError(f"{field_name} cannot contain '..': {raw_path}")
    return path


def get_manifest_path(manifest: dict[str, Any], field_name: str, default: str) -> Path:
    value = manifest.get(field_name, default)
    if not isinstance(value, str):
        raise ManifestError(f"{field_name} must be a project-relative string.")
    return ensure_relative_path(value, field_name)


def parse_constraints(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return value
    raise ManifestError("shared.constraints and asset.constraints must be a string or list of strings.")


def merge_prompt(shared: dict[str, Any], asset: dict[str, Any]) -> str:
    prompt = asset.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ManifestError(f"Asset {asset.get('id', '<missing id>')} must include a non-empty prompt.")

    lines = [prompt.strip()]

    style = asset.get("style", shared.get("style"))
    if style:
        lines.append(f"Style: {style}")

    background = asset.get("background", shared.get("background"))
    if background:
        lines.append(f"Background: {background}")

    asset_type = asset.get("asset_type", shared.get("asset_type"))
    if asset_type:
        lines.append(f"Asset type: {asset_type}")

    size = asset.get("size", shared.get("size"))
    if size:
        lines.append(f"Target size/aspect: {size}")

    constraints = []
    constraints.extend(parse_constraints(shared.get("constraints")))
    constraints.extend(parse_constraints(asset.get("constraints")))
    if constraints:
        lines.append("Constraints: " + "; ".join(item.strip() for item in constraints if item.strip()))

    notes = asset.get("notes")
    if notes:
        lines.append(f"Notes: {notes}")

    return "\n".join(lines)


def validate_manifest(manifest: dict[str, Any]) -> None:
    assets = manifest.get("assets")
    if not isinstance(assets, list) or not assets:
        raise ManifestError("Manifest must include a non-empty assets array.")

    shared = manifest.get("shared", {})
    if shared is not None and not isinstance(shared, dict):
        raise ManifestError("shared must be an object when provided.")

    get_manifest_path(manifest, "output_dir", "output/images")

    seen_ids: set[str] = set()
    seen_filenames: set[str] = set()
    for index, asset in enumerate(assets):
        if not isinstance(asset, dict):
            raise ManifestError(f"assets[{index}] must be an object.")
        asset_id = asset.get("id")
        if not isinstance(asset_id, str) or not asset_id.strip():
            raise ManifestError(f"assets[{index}].id must be a non-empty string.")
        if asset_id in seen_ids:
            raise ManifestError(f"Duplicate asset id: {asset_id}")
        seen_ids.add(asset_id)

        filename = asset.get("filename", f"{slugify(asset_id)}.png")
        ensure_relative_path(filename, f"assets[{index}].filename")
        if filename in seen_filenames:
            raise ManifestError(f"Duplicate asset filename: {filename}")
        seen_filenames.add(filename)

        merge_prompt(shared or {}, asset)


def build_jobs(
    manifest: dict[str, Any],
    manifest_path: Path,
    project_root: Path,
    result_path: Path,
    run_id: str,
) -> list[Job]:
    shared = manifest.get("shared") or {}
    output_dir = project_root / get_manifest_path(manifest, "output_dir", "output/images")
    work_dir = project_root / ".codex-images" / run_id
    jobs: list[Job] = []

    for asset in manifest["assets"]:
        asset_id = asset["id"].strip()
        filename = asset.get("filename") or f"{slugify(asset_id)}.png"
        output_path = output_dir / ensure_relative_path(filename, f"asset {asset_id} filename")
        job_dir = work_dir / slugify(asset_id)
        jobs.append(
            Job(
                asset=asset,
                prompt=merge_prompt(shared, asset),
                output_path=output_path,
                job_dir=job_dir,
                job_file=job_dir / "job.json",
                result_file=job_dir / "result.json",
                stdout_file=job_dir / "stdout.txt",
                stderr_file=job_dir / "stderr.txt",
            )
        )

    write_json(
        work_dir / "batch.json",
        {
            "run_id": run_id,
            "manifest": str(manifest_path),
            "result": str(result_path),
            "project_root": str(project_root),
            "created_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    return jobs


def initial_result(manifest: dict[str, Any], manifest_path: Path, run_id: str) -> dict[str, Any]:
    return {
        "run_id": run_id,
        "status": "running",
        "project": manifest.get("project"),
        "manifest": str(manifest_path),
        "backend": BACKEND,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "finished_at": None,
        "quota_note": manifest.get("quota_note"),
        "assets": [],
        "errors": [],
    }


def load_existing_result(result_path: Path) -> dict[str, Any] | None:
    if not result_path.exists():
        return None
    with result_path.open("r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ManifestError(f"Existing result is not an object: {result_path}")
    return data


def completed_asset_ids(result: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for item in result.get("assets", []):
        if item.get("status") == "completed" and item.get("id"):
            path = item.get("path")
            if path and Path(path).exists():
                ids.add(str(item["id"]))
    return ids


def upsert_asset_result(result: dict[str, Any], asset_result: dict[str, Any]) -> None:
    asset_id = asset_result.get("id")
    if not asset_id:
        return
    assets = result.setdefault("assets", [])
    for index, existing in enumerate(assets):
        if existing.get("id") == asset_id:
            assets[index] = asset_result
            return
    assets.append(asset_result)


def append_error(result: dict[str, Any], asset_id: str, message: str) -> None:
    errors = result.setdefault("errors", [])
    errors.append({"id": asset_id, "message": message, "at": datetime.now(timezone.utc).isoformat()})


def create_child_prompt(job: Job, project_root: Path) -> str:
    return f"""Use the $imagegen skill to generate exactly one project-bound image asset.

You are running as a child worker for the $images batch skill. Follow this contract exactly.

Read the job file:
{job.job_file}

Generate the requested image asset and save the final selected image exactly here:
{job.output_path}

Requirements:
- Use the existing built-in image generation path available to Codex.
- Treat the prompt in the job file as authoritative.
- If the prompt or job asks for transparency, follow the imagegen skill's transparent-image workflow and save the final transparent PNG/WebP to the target path.
- Do not overwrite unrelated files.
- Create parent directories if needed.
- After the asset is saved, write this result JSON exactly here:
{job.result_file}
- Before finishing, verify that both the image asset and the result JSON exist.

The result JSON must be an object with these fields:
{{
  "id": "<asset id>",
  "status": "completed",
  "path": "<absolute final image path>",
  "prompt": "<final prompt used>",
  "backend": "{BACKEND}",
  "error": null
}}

If generation fails, write the same JSON object with:
- "status": "failed"
- "path": null
- "error": a concise failure message

Do not finish until the result JSON exists. Your working directory is:
{project_root}
"""


def job_payload(job: Job, manifest: dict[str, Any], project_root: Path) -> dict[str, Any]:
    shared = manifest.get("shared") or {}
    return {
        "id": job.asset["id"],
        "project": manifest.get("project"),
        "output_path": str(job.output_path),
        "prompt": job.prompt,
        "raw_asset": job.asset,
        "shared": shared,
        "backend": BACKEND,
        "project_root": str(project_root),
        "result_path": str(job.result_file),
    }


async def run_job(
    job: Job,
    manifest: dict[str, Any],
    project_root: Path,
    codex_bin: str,
    model: str | None,
    dry_run: bool,
) -> dict[str, Any]:
    job.job_dir.mkdir(parents=True, exist_ok=True)
    write_json(job.job_file, job_payload(job, manifest, project_root))
    prompt = create_child_prompt(job, project_root)
    (job.job_dir / "prompt.txt").write_text(prompt, encoding="utf-8")

    if dry_run:
        return {
            "id": job.asset["id"],
            "status": "dry-run",
            "path": str(job.output_path),
            "prompt": job.prompt,
            "backend": BACKEND,
            "job_file": str(job.job_file),
            "prompt_file": str(job.job_dir / "prompt.txt"),
            "error": None,
        }

    command = [
        codex_bin,
        "exec",
        "--cd",
        str(project_root),
        "--skip-git-repo-check",
        "--sandbox",
        "danger-full-access",
    ]
    if model:
        command.extend(["--model", model])
    command.append(prompt)

    started = time.time()
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=str(project_root),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    job.stdout_file.write_bytes(stdout or b"")
    job.stderr_file.write_bytes(stderr or b"")

    if job.result_file.exists():
        try:
            child_result = read_json(job.result_file)
        except ManifestError as exc:
            if process.returncode == 0 and job.output_path.exists():
                child_result = {
                    "id": job.asset["id"],
                    "status": "completed",
                    "path": str(job.output_path),
                    "prompt": job.prompt,
                    "backend": BACKEND,
                    "error": None,
                    "warning": f"invalid child result JSON was ignored: {exc}",
                }
            else:
                child_result = {
                    "id": job.asset["id"],
                    "status": "failed",
                    "path": None,
                    "prompt": job.prompt,
                    "backend": BACKEND,
                    "error": str(exc),
                }
    elif process.returncode == 0 and job.output_path.exists():
        child_result = {
            "id": job.asset["id"],
            "status": "completed",
            "path": str(job.output_path),
            "prompt": job.prompt,
            "backend": BACKEND,
            "error": None,
            "warning": f"codex exec exited 0 and saved {job.output_path}, but did not write {job.result_file}; parent synthesized the result entry",
        }
    else:
        child_result = {
            "id": job.asset["id"],
            "status": "failed",
            "path": None,
            "prompt": job.prompt,
            "backend": BACKEND,
            "error": f"codex exec exited {process.returncode} without writing {job.result_file}",
        }

    child_result.setdefault("id", job.asset["id"])
    child_result.setdefault("prompt", job.prompt)
    child_result.setdefault("backend", BACKEND)
    child_result["exit_code"] = process.returncode
    child_result["duration_seconds"] = round(time.time() - started, 2)
    child_result["stdout"] = str(job.stdout_file)
    child_result["stderr"] = str(job.stderr_file)
    return child_result


async def run_jobs(
    jobs: list[Job],
    manifest: dict[str, Any],
    project_root: Path,
    result: dict[str, Any],
    result_path: Path,
    concurrency: int,
    codex_bin: str,
    model: str | None,
    dry_run: bool,
    fail_fast: bool,
) -> None:
    semaphore = asyncio.Semaphore(concurrency)
    stop = asyncio.Event()

    async def worker(job: Job) -> None:
        if stop.is_set():
            return
        async with semaphore:
            if stop.is_set():
                return
            asset_result = await run_job(job, manifest, project_root, codex_bin, model, dry_run)
            upsert_asset_result(result, asset_result)
            if asset_result.get("status") == "failed":
                append_error(result, str(job.asset["id"]), str(asset_result.get("error") or "unknown failure"))
                if fail_fast:
                    stop.set()
            write_json(result_path, result)

    await asyncio.gather(*(worker(job) for job in jobs))


def resolve_concurrency(manifest: dict[str, Any], override: int | None) -> int:
    raw = override if override is not None else manifest.get("concurrency", DEFAULT_CONCURRENCY)
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ManifestError("concurrency must be an integer.") from exc
    if value < 1:
        raise ManifestError("concurrency must be at least 1.")
    return value


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Generate project image assets from a JSON manifest via codex exec.")
    parser.add_argument("manifest", type=Path, help="Path to the images manifest JSON.")
    parser.add_argument("--project-root", type=Path, default=Path.cwd(), help="Project root for output paths.")
    parser.add_argument("--result", type=Path, help="Path for the merged result JSON.")
    parser.add_argument("--concurrency", type=int, help="Override manifest concurrency.")
    parser.add_argument("--resume", action="store_true", help="Skip completed assets already present in the result JSON.")
    parser.add_argument("--dry-run", action="store_true", help="Write job prompts/results without invoking codex exec.")
    parser.add_argument("--fail-fast", action="store_true", help="Stop scheduling after the first failed job.")
    parser.add_argument("--codex-bin", default=shutil.which("codex") or "codex", help="Path to the codex executable.")
    parser.add_argument("--model", help="Optional model to pass to codex exec.")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    manifest_path = args.manifest.expanduser().resolve()
    project_root = args.project_root.expanduser().resolve()
    manifest = read_json(manifest_path)
    validate_manifest(manifest)

    run_id = manifest.get("run_id") or f"images-{utc_stamp()}"
    output_dir = project_root / get_manifest_path(manifest, "output_dir", "output/images")
    result_path = args.result.expanduser().resolve() if args.result else output_dir / f"{run_id}.results.json"
    concurrency = resolve_concurrency(manifest, args.concurrency)
    if not args.concurrency and concurrency > MAX_DEFAULT_CONCURRENCY:
        print(
            f"warning: manifest concurrency is {concurrency}; conservative default is {DEFAULT_CONCURRENCY}-{MAX_DEFAULT_CONCURRENCY}",
            file=sys.stderr,
        )

    if not args.dry_run and not shutil.which(args.codex_bin) and not Path(args.codex_bin).exists():
        raise ManifestError(f"codex executable not found: {args.codex_bin}")

    existing = load_existing_result(result_path) if args.resume else None
    result = existing if existing else initial_result(manifest, manifest_path, run_id)

    jobs = build_jobs(manifest, manifest_path, project_root, result_path, run_id)
    if args.resume:
        done = completed_asset_ids(result)
        jobs = [job for job in jobs if job.asset["id"] not in done]

    output_dir.mkdir(parents=True, exist_ok=True)
    write_json(result_path, result)

    if not jobs:
        result["status"] = "completed"
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        write_json(result_path, result)
        print(f"No pending jobs. Result: {result_path}")
        return 0

    asyncio.run(
        run_jobs(
            jobs=jobs,
            manifest=manifest,
            project_root=project_root,
            result=result,
            result_path=result_path,
            concurrency=concurrency,
            codex_bin=args.codex_bin,
            model=args.model,
            dry_run=args.dry_run,
            fail_fast=args.fail_fast,
        )
    )

    statuses = [item.get("status") for item in result.get("assets", [])]
    if args.dry_run:
        result["status"] = "dry-run"
    elif statuses and all(status == "completed" for status in statuses) and len(statuses) == len(manifest["assets"]):
        result["status"] = "completed"
    elif any(status == "completed" for status in statuses):
        result["status"] = "partial"
    else:
        result["status"] = "failed"
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    write_json(result_path, result)
    print(f"Result: {result_path}")
    return 0 if result["status"] in {"completed", "dry-run"} else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except ManifestError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)
