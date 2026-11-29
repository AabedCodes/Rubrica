#!/usr/bin/env python3
"""Model-file gate (E8, C15, T-30).

Usage: python scripts/check_models.py [--dir STAGED_MODEL_DIR] [--root REPO]

Fails (exit 1) when:
  - aibom/models.lock doesn't pin an exact 40-hex upstream revision, pins
    weights in a format other than .safetensors, or has a hash that isn't
    64 hex characters;
  - a pickle-capable model file (.pkl, .pickle, .pt, .pth, .bin, .ckpt,
    .joblib) is anywhere in the repository;
  - with --dir: the staged files don't match the lock's SHA-256 values. This
    uses the same function the embedding service calls before loading
    (backend/retrieval/model_files.py), so CI and runtime agree.
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "aibom" / "models.lock"
PICKLE_CAPABLE = {".pkl", ".pickle", ".pt", ".pth", ".bin", ".ckpt", ".joblib"}
SKIP = {".git", "node_modules", ".venv", "__pycache__", "dist", "build", ".pytest_cache"}
HEX40 = re.compile(r"^[0-9a-f]{40}$")
HEX64 = re.compile(r"^[0-9a-f]{64}$")


def check_lock(lock: Path) -> list[str]:
    problems = []
    data = tomllib.loads(lock.read_text(encoding="utf-8"))
    for name, model in data.items():
        if not HEX40.match(str(model.get("revision", ""))):
            problems.append(f"{lock.name} [{name}]: revision must be a full 40-hex commit")
        files = model.get("files", {})
        weights = [f for f in files if Path(f).suffix in PICKLE_CAPABLE | {".safetensors"}]
        if not any(f.endswith(".safetensors") for f in weights):
            problems.append(f"{lock.name} [{name}]: no .safetensors weights pinned")
        for f, digest in files.items():
            if Path(f).suffix.lower() in PICKLE_CAPABLE:
                problems.append(f"{lock.name} [{name}]: pickle-capable file pinned: {f}")
            if not HEX64.match(str(digest)):
                problems.append(f"{lock.name} [{name}]: {f} hash is not a SHA-256")
    return problems


def find_pickle_files(root: Path) -> list[Path]:
    hits = []
    for path in root.rglob("*"):
        if set(path.relative_to(root).parts) & SKIP:
            continue
        if path.is_file() and path.suffix.lower() in PICKLE_CAPABLE:
            hits.append(path)
    return sorted(hits)


def check_staged(model_dir: Path, lock: Path) -> list[str]:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from backend.retrieval.model_files import verify_embedding_files

    try:
        verify_embedding_files(model_dir, lock)
    except (ValueError, OSError) as exc:
        return [f"{model_dir}: {exc}"]
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--lock", type=Path, default=None)
    ap.add_argument("--dir", type=Path, help="a staged model directory to verify against the lock")
    args = ap.parse_args(argv)
    lock = args.lock or args.root / "aibom" / "models.lock"

    problems = check_lock(lock)
    problems += [
        f"pickle-capable model file in the repo: {p.relative_to(args.root)}"
        for p in find_pickle_files(args.root)
    ]
    if args.dir:
        problems += check_staged(args.dir, lock)
    for p in problems:
        print(f"  FAIL {p}")
    print(f"check_models: {'FAIL' if problems else 'PASS'} ({len(problems)} problem(s))")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
