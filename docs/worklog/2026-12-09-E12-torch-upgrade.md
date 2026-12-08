# E12: torch 2.10.0 to 2.14.1

- **Author:** E (@AabedCodes)
- **Date finished:** 2026-12-09
- **PR / commits:** branch `e/E12-torch-update`
- **Threats / controls:** T-30, T-36, C14
- **Feeds report sections:** §4, §8
- **AI assistance:** Claude Code (Claude Opus 5.5): the upgrade, the checks and this entry

## What was done

- torch 2.10.0 to 2.14.1 (CPU build) in the `embedding` extra. No other package version changed.
- Removed the torch acceptance and the six stale transformers acceptances, which were all due to expire on 9 Dec.

## How

`uv add --optional embedding torch==2.14.1` in `backend/`, after the admission check (PASS).

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Upgrade | Renew the acceptance | The scanners no longer list 2.14.1 under PYSEC-2026-139, and the upgrade also leaves GHSA-rrmf-rvhw-rf47 (listed for 2.10.0 to 2.12.1) behind |
| 2.14.1 | 2.15.0 | A patch release, published 30 Sep; 2.15.0 is a new minor release |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- `supply_chain.sh deps` with no acceptances: PASS (1 Low, 2 Medium).
- Embeddings: 8 texts (including empty, Arabic and over 512 tokens), networking off. torch 2.10.0 with transformers 4.57.6 against torch 2.14.1 with transformers 5.22.0: all 384 values identical in every vector, so stored vectors don't need rebuilding (T-36). The old side was an existing local image, which is why its transformers is older.
- Image builds and the Compose smoke test: left to CI.

## Open items

- **§8 residual:** the advisory's `.pt2` loading code is still in torch. 2.14.1, 2.15.0 and upstream `main` still fall back to `torch.load(..., weights_only=False)` in `_export/serde/serialize.py`, and the proposed fix (pytorch PR 176791) was closed unmerged. The scanners are quiet because the advisory's affected range ends at 2.10.0. What protects Rubrica is that it never loads `.pt2` files: only hash-checked `.safetensors` (`backend/retrieval/embedding.py`).
- `docs/matrix/rubrica-matrix.xlsx` still shows torch 2.10.0 and 13 remediation rows; rebuild it with `make verify`, then `python scripts/build_matrix.py`.
