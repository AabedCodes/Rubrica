#!/usr/bin/env python3
"""Are we affected? Search the merged SBOM for a component (E8, E16 advisory drill).

Usage: python scripts/am_i_affected.py NAME [VERSION_SPEC] [--sbom build/sbom/rubrica.cdx.json]

NAME matches a component's name, group/name or purl (case-insensitive,
exact name or substring of the purl). VERSION_SPEC is optional and uses
comma-separated comparisons: "==1.2.3", "<2.0", ">=4.0,<4.57.7". Prints every
matching component with its version, purl and the SBOMs it came from (which
image or lockfile, hence which service), then a one-line verdict.

Exit code: 0 not affected, 1 affected, 2 bad input. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

DEFAULT_SBOM = Path(__file__).resolve().parent.parent / "build" / "sbom" / "rubrica.cdx.json"
OPS = ("==", "!=", ">=", "<=", ">", "<")


def parse_version(v: str) -> tuple:
    """Loose numeric version key: '4.57.6' -> (4, 57, 6); suffixes compare after numbers."""
    parts = re.split(r"[.\-+_]", v.strip().lstrip("vV"))
    key = []
    for p in parts:
        m = re.match(r"^(\d+)(.*)$", p)
        if m:
            key.append((int(m.group(1)), m.group(2)))
        elif p:
            key.append((-1, p))
    return tuple(key)


def matches_spec(version: str, spec: str | None) -> bool:
    if not spec:
        return True
    v = parse_version(version)
    for clause in (c.strip() for c in spec.split(",") if c.strip()):
        op = next((o for o in OPS if clause.startswith(o)), None)
        if op is None:
            raise ValueError(f"bad version clause {clause!r}: use ==, !=, >=, <=, > or <")
        target = parse_version(clause[len(op) :])
        ok = {
            "==": v == target,
            "!=": v != target,
            ">=": v >= target,
            "<=": v <= target,
            ">": v > target,
            "<": v < target,
        }[op]
        if not ok:
            return False
    return True


def name_matches(component: dict, name: str) -> bool:
    n = name.lower()
    full = f"{component.get('group', '')}/{component.get('name', '')}".lower().strip("/")
    purl = (component.get("purl") or "").lower()
    return component.get("name", "").lower() == n or full == n or (n in purl and len(n) > 2)


def sources(component: dict) -> list[str]:
    return [
        p["value"] for p in component.get("properties", []) if p.get("name") == "rubrica:source"
    ]


def search(sbom: dict, name: str, spec: str | None) -> tuple[list[dict], list[dict]]:
    named = [c for c in sbom.get("components", []) if name_matches(c, name)]
    affected = [c for c in named if matches_spec(str(c.get("version", "")), spec)]
    return named, affected


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("name")
    ap.add_argument("spec", nargs="?")
    ap.add_argument("--sbom", type=Path, default=DEFAULT_SBOM)
    args = ap.parse_args(argv)
    if not args.sbom.exists():
        print(f"no SBOM at {args.sbom}: run `make sbom` (or download the CI sbom artifact)")
        return 2
    sbom = json.loads(args.sbom.read_text(encoding="utf-8"))
    try:
        named, affected = search(sbom, args.name, args.spec)
    except ValueError as exc:
        print(exc)
        return 2

    stamp = (sbom.get("metadata") or {}).get("timestamp", "unknown time")
    print(f"am_i_affected: {args.name} {args.spec or '(any version)'} in {args.sbom} ({stamp})")
    for c in named:
        hit = "AFFECTED" if c in affected else "present "
        print(f"  {hit} {c.get('name')} {c.get('version', '?')}  {c.get('purl', '')}")
        print(f"           used in: {', '.join(sources(c)) or 'unknown'}")
    if affected:
        print(f"VERDICT: affected ({len(affected)} component(s)); see 'used in' for the services")
        return 1
    if named:
        print("VERDICT: not affected (component present, version outside the range)")
    else:
        print("VERDICT: not affected (component not in the SBOM)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
