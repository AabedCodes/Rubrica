"""T-15: a typosquatted package runs in the document parser.

C14's admission check is the first layer (tests/unit/test_admission_check.py). This is the
second: what malicious code could reach from inside the parser container. It checks the
deployed configuration; scripts/egress_smoke.sh tries real connections from inside the
running container in CI's compose-smoke job.
"""

from pathlib import Path

import yaml

from tests.verification.framework import verification

ROOT = Path(__file__).resolve().parents[2]


@verification(
    threat="T-15",
    control=["C14", "C16"],
    location="deploy/docker-compose.yml:parser; scripts/egress_smoke.sh",
    canary="input: the parser service as Compose would start it",
    expected=(
        "No network, no secret, no credential or database setting in the environment, a "
        "read-only root filesystem, no capabilities, and only the two parse volumes. CI's "
        "compose-smoke job tests the running container's network."
    ),
)
def test_t15_parser_has_nothing_to_steal_and_no_way_out(observed, evidence):
    compose = yaml.safe_load((ROOT / "deploy/docker-compose.yml").read_text(encoding="utf-8"))
    parser = compose["services"]["parser"]
    environment = sorted(parser.get("environment", {}))
    volumes = sorted(v.split(":")[0] for v in parser["volumes"])
    smoke = (ROOT / "scripts/egress_smoke.sh").read_text(encoding="utf-8")

    evidence("environment", environment)
    evidence("volumes", volumes)
    observed(
        f"network_mode {parser['network_mode']}; secrets {parser.get('secrets', [])}; "
        f"environment {environment}; volumes {volumes}; read_only {parser['read_only']}; "
        f"cap_drop {parser['cap_drop']}"
    )
    assert parser["network_mode"] == "none" and "networks" not in parser
    assert not parser.get("secrets") and "env_file" not in parser
    words = ("SECRET", "PASSWORD", "TOKEN", "KEY", "POSTGRES", "DB_")
    assert not [name for name in environment if any(w in name for w in words)]
    assert volumes == ["parse-in", "parse-out"]
    assert parser["read_only"] is True and parser["cap_drop"] == ["ALL"]
    assert "no-new-privileges:true" in parser["security_opt"]
    assert "parser" in smoke
