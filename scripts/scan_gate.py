#!/usr/bin/env python3
"""Vulnerability gate for scanner output (E8, C14).

Usage: python scripts/scan_gate.py REPORT.json [MORE.json ...]
                                   [--accepted security/accepted-findings.toml]
                                   [--require-fix] [--today YYYY-MM-DD]

Reads Trivy JSON (`trivy ... --format json`) and OSV-Scanner JSON
(`osv-scanner --format json`) and fails (exit 1) on any High or Critical
finding that isn't accepted. With --require-fix (used for container images),
only findings that have a fixed version count, as in E8's `images` rule.

An accepted finding needs an entry in security/accepted-findings.toml:

    [[finding]]
    id = "CVE-2026-12345"          # or GHSA-..., matched against id and aliases
    package = "minimatch"          # optional: limit to one package
    justification = "dev-only lint dependency; not shipped (Appendix C: accept, Low)"
    expires = 2026-12-31
    owner = "E"

An expired acceptance counts as not accepted. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import sys
import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path

BLOCKING = {"HIGH", "CRITICAL"}
DEFAULT_ACCEPTED = Path(__file__).resolve().parent.parent / "security" / "accepted-findings.toml"


@dataclass(frozen=True)
class Finding:
    id: str
    aliases: tuple[str, ...]
    package: str
    version: str
    severity: str
    fixed: str
    target: str
    source: str

    def ids(self) -> set[str]:
        return {self.id, *self.aliases}


def _cvss_to_severity(score: str | float | None) -> str:
    try:
        s = float(score)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "UNKNOWN"
    if s >= 9.0:
        return "CRITICAL"
    if s >= 7.0:
        return "HIGH"
    if s >= 4.0:
        return "MEDIUM"
    return "LOW" if s > 0 else "UNKNOWN"


def parse_trivy(doc: dict, source: str) -> list[Finding]:
    out = []
    for result in doc.get("Results") or []:
        for v in result.get("Vulnerabilities") or []:
            out.append(
                Finding(
                    id=v.get("VulnerabilityID", "?"),
                    aliases=tuple(),
                    package=v.get("PkgName", "?"),
                    version=v.get("InstalledVersion", ""),
                    severity=(v.get("Severity") or "UNKNOWN").upper(),
                    fixed=v.get("FixedVersion") or "",
                    target=result.get("Target", ""),
                    source=source,
                )
            )
    return out


def parse_osv(doc: dict, source: str) -> list[Finding]:
    out = []
    for result in doc.get("results") or []:
        target = (result.get("source") or {}).get("path", "")
        for pkg in result.get("packages") or []:
            info = pkg.get("package") or {}
            vulns = {v["id"]: v for v in pkg.get("vulnerabilities") or [] if "id" in v}
            for group in pkg.get("groups") or [{"ids": [i]} for i in vulns]:
                ids = group.get("ids") or []
                if not ids:
                    continue
                aliases = tuple(
                    sorted({a for i in ids for a in vulns.get(i, {}).get("aliases", [])})
                )
                fixed = ""
                for i in ids:
                    for aff in vulns.get(i, {}).get("affected", []):
                        for rng in aff.get("ranges", []):
                            for ev in rng.get("events", []):
                                fixed = fixed or ev.get("fixed", "")
                out.append(
                    Finding(
                        id=ids[0],
                        aliases=tuple(ids[1:]) + aliases,
                        package=info.get("name", "?"),
                        version=info.get("version", ""),
                        severity=_cvss_to_severity(group.get("max_severity")),
                        fixed=fixed,
                        target=target,
                        source=source,
                    )
                )
    return out


def load_findings(path: Path) -> list[Finding]:
    doc = json.loads(path.read_text(encoding="utf-8"))
    if "Results" in doc or doc.get("SchemaVersion"):
        return parse_trivy(doc, path.name)
    if "results" in doc:
        return parse_osv(doc, path.name)
    raise ValueError(f"{path}: not a Trivy or OSV-Scanner JSON report")


def load_accepted(path: Path) -> list[dict]:
    if not path.exists():
        return []
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    entries = data.get("finding", [])
    for e in entries:
        missing = [k for k in ("id", "justification", "expires") if k not in e]
        if missing:
            raise ValueError(f"{path}: entry {e.get('id', '?')} lacks {', '.join(missing)}")
    return entries


def gate(findings, accepted, today: date, require_fix: bool):
    blocking, accepted_hits, expired = [], [], []
    for f in findings:
        if f.severity not in BLOCKING or (require_fix and not f.fixed):
            continue
        match = next(
            (
                a
                for a in accepted
                if a["id"] in f.ids() and a.get("package", f.package).lower() == f.package.lower()
            ),
            None,
        )
        if match is None:
            blocking.append(f)
        elif match["expires"] < today:
            expired.append((f, match))
        else:
            accepted_hits.append((f, match))
    return blocking, accepted_hits, expired


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("reports", nargs="+", type=Path)
    ap.add_argument("--accepted", type=Path, default=DEFAULT_ACCEPTED)
    ap.add_argument("--require-fix", action="store_true")
    ap.add_argument("--today", type=date.fromisoformat, default=date.today())
    args = ap.parse_args(argv)

    findings = [f for p in args.reports for f in load_findings(p)]
    blocking, ok, expired = gate(
        findings, load_accepted(args.accepted), args.today, args.require_fix
    )
    counts: dict[str, int] = {}
    for f in findings:
        counts[f.severity] = counts.get(f.severity, 0) + 1
    print(
        f"scan_gate: {len(findings)} findings {dict(sorted(counts.items()))} in "
        f"{', '.join(p.name for p in args.reports)}"
    )
    for f, a in ok:
        print(f"  ACCEPTED {f.severity:8} {f.id} {f.package} {f.version} until {a['expires']}")
    for f, a in expired:
        print(
            f"  EXPIRED  {f.severity:8} {f.id} {f.package} {f.version} "
            f"(acceptance ended {a['expires']})"
        )
    for f in blocking:
        fix = f"fix: {f.fixed}" if f.fixed else "no fix yet"
        print(f"  BLOCKING {f.severity:8} {f.id} {f.package} {f.version} ({fix}) in {f.target}")
    if blocking or expired:
        print(
            "scan_gate: FAIL (fix it, or accept it in security/accepted-findings.toml with a "
            "justification and expiry)"
        )
        return 1
    print("scan_gate: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
