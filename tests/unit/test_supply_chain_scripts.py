"""Unit tests for the E8 supply-chain scripts: scan_gate, merge_sbom, am_i_affected,
check_models, check_admission. Offline; inputs are small fixtures."""

import json
from datetime import date

import am_i_affected as aia
import check_admission as ca
import check_models as cm
import merge_sbom as ms
import pytest
import scan_gate as sg

# ---------------------------------------------------------------- scan_gate


def trivy(*vulns):
    return {
        "SchemaVersion": 2,
        "Results": [
            {
                "Target": "uv.lock",
                "Vulnerabilities": [
                    {
                        "VulnerabilityID": i,
                        "PkgName": p,
                        "InstalledVersion": "1.0",
                        "FixedVersion": fix,
                        "Severity": sev,
                    }
                    for i, p, sev, fix in vulns
                ],
            }
        ],
    }


def osv(pkg, ids, score, fixed="2.0"):
    return {
        "results": [
            {
                "source": {"path": "/src/backend/uv.lock"},
                "packages": [
                    {
                        "package": {"name": pkg, "version": "1.0", "ecosystem": "PyPI"},
                        "vulnerabilities": [
                            {
                                "id": ids[0],
                                "aliases": ids[1:],
                                "affected": [{"ranges": [{"events": [{"fixed": fixed}]}]}],
                            }
                        ],
                        "groups": [{"ids": ids[:1], "max_severity": score}],
                    }
                ],
            }
        ]
    }


def write(tmp_path, name, doc):
    p = tmp_path / name
    p.write_text(json.dumps(doc))
    return p


ACCEPT = """
[[finding]]
id = "CVE-1"
package = "lib"
justification = "not reachable"
expires = 2026-12-09
"""


def test_gate_blocks_high_and_critical_only(tmp_path):
    rep = write(
        tmp_path, "t.json", trivy(("CVE-1", "lib", "HIGH", "2.0"), ("CVE-2", "lib", "MEDIUM", ""))
    )
    assert sg.main([str(rep), "--accepted", str(tmp_path / "none.toml")]) == 1
    rep = write(tmp_path, "t.json", trivy(("CVE-2", "lib", "MEDIUM", "")))
    assert sg.main([str(rep), "--accepted", str(tmp_path / "none.toml")]) == 0


def test_gate_acceptance_and_expiry(tmp_path):
    rep = write(tmp_path, "t.json", trivy(("CVE-1", "lib", "CRITICAL", "2.0")))
    acc = tmp_path / "a.toml"
    acc.write_text(ACCEPT)
    assert sg.main([str(rep), "--accepted", str(acc), "--today", "2026-12-01"]) == 0
    assert sg.main([str(rep), "--accepted", str(acc), "--today", "2026-12-10"]) == 1  # expired


def test_gate_require_fix_ignores_unfixed(tmp_path):
    rep = write(tmp_path, "t.json", trivy(("CVE-9", "openssl", "HIGH", "")))
    assert sg.main([str(rep), "--require-fix", "--accepted", str(tmp_path / "x.toml")]) == 0
    assert sg.main([str(rep), "--accepted", str(tmp_path / "x.toml")]) == 1


def test_gate_reads_osv_and_matches_aliases(tmp_path):
    rep = write(tmp_path, "o.json", osv("lib", ["GHSA-aaaa", "CVE-1"], "7.5"))
    findings = sg.load_findings(rep)
    assert findings[0].severity == "HIGH" and "CVE-1" in findings[0].ids()
    acc = tmp_path / "a.toml"
    acc.write_text(ACCEPT)
    assert sg.main([str(rep), "--accepted", str(acc), "--today", "2026-12-01"]) == 0


def test_accepted_entry_needs_justification_and_expiry(tmp_path):
    acc = tmp_path / "a.toml"
    acc.write_text('[[finding]]\nid = "CVE-1"\n')
    with pytest.raises(ValueError, match="justification"):
        sg.load_accepted(acc)


def test_repository_acceptances_are_well_formed():
    entries = sg.load_accepted(sg.DEFAULT_ACCEPTED)
    assert all(isinstance(e["expires"], date) and e["justification"] for e in entries)


# ---------------------------------------------------------------- merge_sbom + am_i_affected


def cdx(name, *components):
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "metadata": {"component": {"name": name}},
        "components": [
            {"type": "library", "name": n, "version": v, "purl": f"pkg:pypi/{n}@{v}"}
            for n, v in components
        ],
    }


def test_merge_dedupes_and_records_sources(tmp_path):
    a = write(tmp_path, "a.json", cdx("backend/uv.lock", ("mistune", "3.3.4"), ("torch", "2.10.0")))
    b = write(tmp_path, "b.json", cdx("rubrica-web", ("mistune", "3.3.4")))
    out = tmp_path / "m.json"
    assert ms.main([str(out), str(a), str(b), "--aibom", str(ms.DEFAULT_AIBOM)]) == 0
    merged = json.loads(out.read_text())
    mistune = [c for c in merged["components"] if c["name"] == "mistune"]
    assert len(mistune) == 1
    assert aia.sources(mistune[0]) == ["backend/uv.lock", "rubrica-web"]
    assert any(c["name"] == "bge-small-en-v1.5" for c in merged["components"])  # AI-BOM merged
    assert merged["services"], "the model provider service comes from the AI-BOM"


def test_am_i_affected_version_ranges(tmp_path):
    sbom = cdx("x", ("transformers", "4.57.6"), ("mistune", "3.3.4"))
    for c in sbom["components"]:
        c["properties"] = [{"name": "rubrica:source", "value": "rubrica-embedding"}]
    path = write(tmp_path, "s.json", sbom)
    assert aia.main(["transformers", "<5.3.0", "--sbom", str(path)]) == 1
    assert aia.main(["transformers", ">=5.0,<6", "--sbom", str(path)]) == 0
    assert aia.main(["mistune", "==3.3.4", "--sbom", str(path)]) == 1
    assert aia.main(["left-pad", "--sbom", str(path)]) == 0
    assert aia.main(["mistune", "~=3", "--sbom", str(path)]) == 2  # bad spec


def test_version_parsing():
    assert aia.matches_spec("4.57.6", ">=4.0,<4.57.7")
    assert not aia.matches_spec("4.57.10", "<4.57.7")
    assert aia.matches_spec("v1.2", "==1.2")


# ---------------------------------------------------------------- check_models


def test_repository_model_lock_passes():
    assert cm.main([]) == 0


def test_pickle_file_in_repo_fails(tmp_path):
    (tmp_path / "aibom").mkdir()
    (tmp_path / "aibom" / "models.lock").write_text(
        '[embedding]\nrevision = "' + "a" * 40 + '"\n[embedding.files]\n'
        '"model.safetensors" = "' + "b" * 64 + '"\n'
    )
    assert cm.main(["--root", str(tmp_path)]) == 0
    (tmp_path / "models").mkdir()
    (tmp_path / "models" / "weights.pkl").write_bytes(b"CANARY-T30")
    assert cm.main(["--root", str(tmp_path)]) == 1


def test_lock_must_pin_revision_and_safetensors(tmp_path):
    lock = tmp_path / "m.lock"
    lock.write_text('[m]\nrevision = "main"\n[m.files]\n"pytorch_model.bin" = "x"\n')
    problems = cm.check_lock(lock)
    assert any("revision" in p for p in problems)
    assert any("safetensors" in p for p in problems)
    assert any("pickle-capable" in p for p in problems)
    assert any("SHA-256" in p for p in problems)


# ---------------------------------------------------------------- check_admission


def _pkg(name, version):
    return f'[[package]]\nname = "{name}"\nversion = "{version}"\n\n'


UV_BASE = _pkg("fastapi", "1.0") + _pkg("idna", "3.0")
UV_HEAD = UV_BASE + _pkg("pyotp", "2.9.0") + _pkg("tinydep", "0.1")


def test_admission_requires_output_for_new_direct_deps_only(monkeypatch, capsys):
    files = {
        ("base", "backend/uv.lock"): UV_BASE,
        ("head", "backend/uv.lock"): UV_HEAD,
        (
            "head",
            "backend/pyproject.toml",
        ): '[project]\ndependencies = ["fastapi==1.0", "pyotp==2.9.0"]\n',
    }
    monkeypatch.setattr(ca, "git_show", lambda rev, path: files.get((rev, path), ""))
    monkeypatch.setenv("BASE_SHA", "base")
    monkeypatch.setenv("HEAD_SHA", "head")
    monkeypatch.setenv("PR_BODY", "no evidence here")
    assert ca.main() == 1
    out = capsys.readouterr().out
    assert "MISSING pypi pyotp 2.9.0" in out and "transitive" in out and "tinydep" in out
    monkeypatch.setenv("PR_BODY", "```\nadmission_check pypi pyotp 2.9.0\nRESULT: PASS\n```")
    assert ca.main() == 0


def test_admission_npm_lockfile_parsing():
    lock = json.dumps(
        {
            "packages": {
                "": {},
                "node_modules/react": {"version": "19.3.1"},
                "node_modules/a/node_modules/b": {"version": "1.0"},
            }
        }
    )
    assert ca.npm_packages(lock) == {"react": "19.3.1", "b": "1.0"}
    assert ca.direct_npm('{"devDependencies": {"Vite": "8"}}') == {"vite"}
