# D10 Deterministic verification and Person D evidence

- **Author** D (@mahashakshuki)
- **Date finished** 2026-12-02
- **PR / commits** Local verification branch
- **Threats / controls** T-03, T-06, T-08, T-09, T-11, T-13, T-14, T-20, T-24, T-29, T-33, T-34, T-36. C01, C03, C04, C06, C07, C08, C09, C10, C15, C24, C29, C31, C35.
- **Feeds report sections** §2, §3, §4, §8, §9
- **AI assistance** Codex wrote the verification cases, ran the test and Mailpit checks, and updated the evidence.

## What was done

- Added 13 Person D cases using the shared verification framework.
- Updated the local verification database image to match the pgvector 0.8.7 CI pin.
- Recorded evidence, provenance, and planned integration assertions for the final report.

## How

The new cases use existing service entry points and the PostgreSQL fixture
under the real runtime roles. The network and model stand-ins keep deterministic
checks local. The separate Mailpit check sent one synthetic notification over
an isolated Docker network and inspected the captured message.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Record the implemented service boundaries in the framework | Wait for the full UI and agent workflows | The current controls have reproducible evidence, and the remaining integration checks stay visible. |
| Send only a synthetic notification to isolated Mailpit | Require the entire release workflow for SMTP evidence | The SMTP helper can be verified independently of grade approval. |

## Deviations from the plan or `01-interfaces.md`

Some tests cover only the implemented boundary. The report lists the API,
MCP, provider, and grade-release evidence that still depends on integration.
T-29 avoids image-only documents by rejecting them before embedding.

## Evidence

The full backend run passed 172 tests on PostgreSQL 18 and pgvector 0.8.7.
The framework recorded 17 passing verification cases. The
[Person D evidence](../report/person-d-evidence.md) lists the 13 new cases,
the Mailpit check, and the report inputs.

## Open items

Wire the route-level and agent-level cases after the shared identity, release,
and grading services land. Run live T-03 and T-20 with the provider.
