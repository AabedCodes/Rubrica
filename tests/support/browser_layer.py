"""Runs the browser-layer Playwright suite once and returns each test's result (A8).

The suite (frontend/e2e-verification/, frontend/playwright.verification.config.ts)
serves the production front end with the §10 security headers and stubs /api
with canary feedback, so only the browser layer (SafeMarkdown + CSP) is tested.
It reuses the npm Playwright the front end already pins (@playwright/test,
admission-checked in A8), so the Python side needs no new dependency.

Skips, with the reason, when Node, the front end's node_modules or a
Playwright browser isn't available (`npx playwright install chromium`).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from functools import cache
from pathlib import Path
from typing import Any

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
CONFIG = "playwright.verification.config.ts"


def _walk(suite: dict[str, Any]) -> list[dict[str, Any]]:
    specs = list(suite.get("specs", []))
    for child in suite.get("suites", []):
        specs += _walk(child)
    return specs


@cache
def _run() -> dict[str, Any]:
    npx = shutil.which("npx")
    if not npx:
        return {"skip": "needs Node and npx (Node 22, see frontend/README.md)"}
    if not (FRONTEND / "node_modules" / "@playwright" / "test").exists():
        return {"skip": "needs the front end's packages: run `npm ci` in frontend/"}
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        env = {**os.environ, "PLAYWRIGHT_JSON_OUTPUT_FILE": str(report), "CI": "1"}
        proc = subprocess.run(  # noqa: S603 (fixed argv, no shell, no user input)
            [npx, "playwright", "test", "--config", CONFIG, "--reporter=json"],
            cwd=FRONTEND,
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        output = proc.stdout + proc.stderr
        if "Executable doesn't exist" in output or "npx playwright install" in output:
            return {
                "skip": "needs a Playwright browser: `npx playwright install chromium` in frontend/"
            }
        if not report.exists():
            return {
                "error": f"Playwright produced no report (exit {proc.returncode}): {output[-500:]}"
            }
        data = json.loads(report.read_text(encoding="utf-8"))

    results: dict[str, Any] = {}
    for suite in data.get("suites", []):
        for spec in _walk(suite):
            threat = spec["title"].split(":", 1)[0].strip()  # "T-09: ..." -> "T-09"
            test = spec["tests"][0]
            last = test["results"][-1] if test.get("results") else {}
            evidence: dict[str, Any] = {}
            for ann in test.get("annotations", []):
                if ann.get("type") == "evidence":
                    evidence.update(json.loads(ann.get("description", "{}")))
            errors = [e.get("message", "")[:300] for e in last.get("errors", [])]
            results[threat] = {
                "status": last.get("status", "unknown"),
                "evidence": evidence,
                "errors": errors,
            }
    return {"results": results}


def browser_layer_result(threat: str) -> dict[str, Any]:
    """Result of the browser-layer test for `threat` ("T-09", "T-10"), or skip."""
    run = _run()
    if "skip" in run:
        pytest.skip(run["skip"])
    if "error" in run:
        pytest.fail(run["error"])
    if threat not in run["results"]:
        pytest.fail(f"no browser-layer test titled '{threat}: ...' ran")
    return run["results"][threat]
