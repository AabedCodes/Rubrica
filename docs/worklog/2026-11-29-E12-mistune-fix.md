# E12: first real supply-chain finding fixed (mistune) and one accepted (transformers)

- **Author:** E (@AabedCodes)
- **Date finished:** 2026-11-29
- **PR / commits:** this PR (branch `e/E12-mistune-fix`)
- **Threats / controls:** T-26 (DoS through crafted input), T-10 (output rendering), T-30/T-36 (model loading) · C07, C14, C15
- **Feeds report sections:** §4.4 (remediation summary; the before/after for demo step 8)
- **AI assistance:** Claude Code (Claude Opus 5.5) ran the scans, made the change and wrote this entry, under E's direction

## What was done

- The first full scan of `backend/uv.lock` with Trivy 0.76.2 (pinned image digest) found **12 High** findings: 8 in **mistune 3.1.3** and 4 in **transformers 4.57.6**. `frontend/package-lock.json` has no High or Critical findings.
- **mistune: upgraded to 3.3.4.** It went through `uv add` after the admission check passed; 3.3.4 was released on 22 Jul, so the 14-day rule is met. A re-scan shows 0 mistune findings.
- **transformers: accepted until 9 Dec**, recorded in `security/accepted-findings.toml` with a justification per CVE.
- The before and after evidence is in `docs/remediation/2026-11-29-mistune-{before,after}.json` (High/Critical only). Remediation log rows 4 to 6 are filled in.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Upgrade mistune now | accept | it parses Markdown that comes from the grader and students, so DoS input is attacker-reachable (T-26), and the fix is a minor version |
| mistune 3.3.4, not 3.3.0 | the first version fixing most of the CVEs | 3.3.4 fixes all 8 and is months old |
| Accept transformers until submission | upgrade to 5.x now | every CVE needs an untrusted model, custom code or generation config, or a crafted file path. We load one pinned, hash-verified local safetensors model with `local_files_only` and no remote code. A 5.x major upgrade can change embeddings (T-36), which is D's call |
| The acceptance expires on 9 Dec | no expiry | Appendix C requires a review date; `scan_gate.py` fails the build once it passes |
| Separate PR from the E8 gates | one PR | gives a clean before/after commit for the demo, and E8's `deps` gate passes on top of it |

## Evidence

- Before: 12 High (mistune ×8, transformers ×4). After: 4 High (transformers only, accepted).
- `pytest tests` passes (36 passed, 14 database tests skipped without a DB). D's `tests/unit/test_data_sinks.py` gives 4 passed.

## Open items

- **D (Maha):** review the mistune bump (the code in `backend/sinks/text_policy.py` is hers) and evaluate transformers 5.x before 9 Dec.
- **E8:** the `images` job will scan the container images; OSV-Scanner adds a second opinion.
