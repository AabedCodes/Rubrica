#!/usr/bin/env python3
"""Merge CycloneDX SBOMs and the hand-maintained AI-BOM into one file (E8, R11).

Usage: python scripts/merge_sbom.py OUT.json SBOM.json [SBOM.json ...]
                                    [--aibom aibom/aibom.cdx.json]

Inputs are CycloneDX JSON files (Trivy `--format cyclonedx` for the Python
lockfile, the npm lockfile and each container image). Every component keeps a
`rubrica:source` property naming the SBOM it came from, so
scripts/am_i_affected.py can say *where* a component is used. Components are
de-duplicated by purl (or name@version) with their sources combined.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_AIBOM = ROOT / "aibom" / "aibom.cdx.json"


def _key(c: dict) -> str:
    return c.get("purl") or f"{c.get('group', '')}/{c.get('name')}@{c.get('version', '')}"


def _source_label(path: Path, doc: dict) -> str:
    meta = (doc.get("metadata") or {}).get("component") or {}
    return (meta.get("name") or path.stem).removeprefix("/src/")  # scanner mount point


def _add_source(component: dict, label: str) -> None:
    props = component.setdefault("properties", [])
    if not any(p.get("name") == "rubrica:source" and p.get("value") == label for p in props):
        props.append({"name": "rubrica:source", "value": label})


def merge(sboms: list[Path], aibom: Path | None) -> dict:
    components: dict[str, dict] = {}
    services: list[dict] = []
    sources = []
    for path in sboms + ([aibom] if aibom else []):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("bomFormat") != "CycloneDX":
            raise ValueError(f"{path}: not a CycloneDX JSON document")
        label = "aibom" if path == aibom else _source_label(path, doc)
        sources.append(label)
        for comp in doc.get("components") or []:
            comp = json.loads(json.dumps(comp))  # copy
            comp.pop("bom-ref", None) if path != aibom else None
            key = _key(comp)
            if key in components:
                _add_source(components[key], label)
            else:
                _add_source(comp, label)
                components[key] = comp
        services += doc.get("services") or []
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
            "component": {"type": "application", "name": "rubrica", "version": "0.1.0"},
            "properties": [{"name": "rubrica:merged-from", "value": ", ".join(sources)}],
        },
        "components": sorted(
            components.values(), key=lambda c: (c.get("name", ""), c.get("version", ""))
        ),
        "services": services,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("sboms", nargs="+", type=Path)
    ap.add_argument("--aibom", type=Path, default=DEFAULT_AIBOM)
    ap.add_argument("--no-aibom", action="store_true")
    args = ap.parse_args(argv)
    merged = merge(args.sboms, None if args.no_aibom else args.aibom)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    print(
        f"merge_sbom: {len(merged['components'])} components, {len(merged['services'])} services "
        f"from {merged['metadata']['properties'][0]['value']} -> {args.out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
