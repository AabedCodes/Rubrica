#!/usr/bin/env python3
"""PR admission gate (E8, C14, T-16): every new package needs admission output in the PR body.

Usage (CI): BASE_SHA=... HEAD_SHA=... PR_BODY="..." python scripts/check_admission.py

Compares backend/uv.lock and frontend/package-lock.json between the base and
head commits, lists packages that are new or changed version, and fails
(exit 1) unless the PR body contains the admission check's header line for
each: `admission_check pypi <name>` or `admission_check npm <name>`.
The PR body comes from the event payload through an environment variable,
never through shell interpolation.
"""

from __future__ import annotations

import json
import os
import re
import subprocess  # noqa: S404 (fixed git arguments only)
import sys

UV_LOCK = "backend/uv.lock"
NPM_LOCK = "frontend/package-lock.json"
PKG_BLOCK = re.compile(r'^\[\[package\]\]\s*\nname = "([^"]+)"\s*\nversion = "([^"]+)"', re.M)


def git_show(rev: str, path: str) -> str:
    try:
        return subprocess.run(  # noqa: S603 (fixed argv)
            ["git", "show", f"{rev}:{path}"],  # noqa: S607 (git from PATH in CI)
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except subprocess.CalledProcessError:
        return ""


def uv_packages(text: str) -> dict[str, str]:
    return {name.lower(): version for name, version in PKG_BLOCK.findall(text)}


def npm_packages(text: str) -> dict[str, str]:
    if not text.strip():
        return {}
    data = json.loads(text)
    out = {}
    for path, info in (data.get("packages") or {}).items():
        if path.startswith("node_modules/") and "version" in info:
            out[path.rsplit("node_modules/", 1)[1].lower()] = info["version"]
    return out


def changed(base: dict[str, str], head: dict[str, str]) -> list[tuple[str, str]]:
    return sorted((n, v) for n, v in head.items() if base.get(n) != v)


def _req_name(spec: str) -> str:
    return re.split(r"[\s\[<>=!~;]", spec.strip(), maxsplit=1)[0].lower()


def direct_pypi(pyproject_text: str) -> set[str]:
    """Names a person chose: [project] dependencies, optional extras and dependency groups."""
    import tomllib

    if not pyproject_text.strip():
        return set()
    data = tomllib.loads(pyproject_text)
    project = data.get("project", {})
    specs = list(project.get("dependencies", []))
    for group in project.get("optional-dependencies", {}).values():
        specs += group
    for group in data.get("dependency-groups", {}).values():
        specs += [s for s in group if isinstance(s, str)]
    return {_req_name(s) for s in specs}


def direct_npm(package_json_text: str) -> set[str]:
    if not package_json_text.strip():
        return set()
    data = json.loads(package_json_text)
    names = set()
    for key in ("dependencies", "devDependencies", "optionalDependencies"):
        names |= {n.lower() for n in data.get(key, {})}
    return names


def missing_evidence(new: dict[str, list[tuple[str, str]]], body: str) -> list[str]:
    body_l = body.lower()
    missing = []
    for eco, pkgs in new.items():
        for name, version in pkgs:
            if f"admission_check {eco} {name}".lower() not in body_l:
                missing.append(f"{eco} {name} {version}")
    return missing


def main() -> int:
    base, head = os.environ.get("BASE_SHA", ""), os.environ.get("HEAD_SHA", "")
    body = os.environ.get("PR_BODY", "")
    if not base or not head:
        print("check_admission: BASE_SHA and HEAD_SHA are required")
        return 2
    all_changed = {
        "pypi": changed(uv_packages(git_show(base, UV_LOCK)), uv_packages(git_show(head, UV_LOCK))),
        "npm": changed(
            npm_packages(git_show(base, NPM_LOCK)), npm_packages(git_show(head, NPM_LOCK))
        ),
    }
    direct = {
        "pypi": direct_pypi(git_show(head, "backend/pyproject.toml")),
        "npm": direct_npm(git_show(head, "frontend/package.json")),
    }
    new = {eco: [p for p in pkgs if p[0] in direct[eco]] for eco, pkgs in all_changed.items()}
    transitive = {
        eco: [p for p in pkgs if p[0] not in direct[eco]] for eco, pkgs in all_changed.items()
    }
    total = sum(len(v) for v in new.values())
    for eco, pkgs in transitive.items():
        for name, version in pkgs:
            print(
                f"  info    {eco} {name} {version} (transitive: reviewer checks the lockfile diff)"
            )
    if total == 0:
        print("check_admission: no new or changed direct dependencies")
        return 0
    missing = missing_evidence(new, body)
    for eco, pkgs in new.items():
        for name, version in pkgs:
            mark = "MISSING" if f"{eco} {name} {version}" in missing else "ok     "
            print(f"  {mark} {eco} {name} {version}")
    if missing:
        print(
            "check_admission: FAIL: paste "
            "`python scripts/admission_check.py <eco> <name> <version>` "
            f"output into the PR description for {len(missing)} package(s)"
        )
        return 1
    print(f"check_admission: PASS ({total} package(s) with admission output)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
