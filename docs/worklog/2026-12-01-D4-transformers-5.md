# D4 Transformers 5.x compatibility decision

- **Author** D (@mahashakshuki)
- **Date finished** 2026-12-01
- **PR / commits** Local candidate based on #33
- **Threats / controls** T-26, T-30, T-36, C14, C15
- **Feeds report sections** §2, §3, §9
- **AI assistance** Codex evaluated compatibility, regenerated the candidate lockfile, and documented the decision.

## What was done

- Prepared Transformers 5.22.0 and its required safetensors 0.8.0 in the optional embedding group.
- Compared the old and new BGE embeddings and scanned both lockfiles with the Trivy image from #34.

## How

Both versions loaded the same pinned local BGE weights. The comparison ran
with networking disabled and used five synthetic passages and one query.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Adopt 5.22.0 before the Dec 9 expiry | Extend the 4.57.6 security acceptances | The candidate removed all four baseline findings and preserved ranking and vectors on the comparison sample. |

## Deviations from the plan or `01-interfaces.md`

None. The model repository, model revision, and asset hashes are unchanged.

## Evidence

The admission checks passed for both direct versions. The six 384-dimensional
vectors were identical, with maximum element delta 0 and minimum cosine 1.0.
Trivy recognized both lockfiles and reported four High findings against 4.57.6
and zero against 5.22.0.

## Open items

Merge the candidate after the Mistune base and run the repository's full
dependency and image gates. The vector comparison covers the synthetic sample;
run representative retrieval checks before applying the upgrade to an
existing index.
