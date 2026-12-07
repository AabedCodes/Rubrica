# Person D verification evidence

## Implementation and demonstrated controls

| Threat | Control and location | Observed boundary |
|---|---|---|
| T-03 | C04, C35. `backend/retrieval/search.py:search_for_grading` and `backend/release/publication.py:publish_material` | The seeded canary was absent while its material was pending. After a re-authenticated publication it reached grading retrieval as one labelled third-party excerpt. |
| T-06 | C03, C24, C31. `backend/retrieval/search.py:search_for_agent` and the MCP PostgreSQL policies | The chat query retrieved the student comment. A subsequent query targeting another student returned zero grade rows. The caller could still read their own released grade. |
| T-08 | C06. `backend/fetcher/transport.py:fetch_citation` and `backend/fetcher/service.py:record_citation` | The public-origin response was simulated. The fetcher checked the redirect address before opening a second tunnel and saved a blocked snapshot with no text and a redacted denial event. |
| T-09 | C07. `backend/sinks/text_policy.py:clean_model_text` | Two image references were removed from a synthetic reply. The ordinary link remained. |
| T-11, T-24, T-33 | C08. `backend/sinks/grade_email.py:build_grade_email` and `send_grade_email` | The builder takes a roster address and app link. In a separate isolated SMTP smoke test, Mailpit received exactly one message with one roster recipient, the fixed sender, one subject, and one application link. |
| T-13 | C03, C24. `backend/retrieval/search.py:search_for_grading` | Chat retrieval returned one matching student comment. Grading retrieval returned zero blog canary chunks. |
| T-14 | C04, C29, C31. `backend/app/course_content.py:upload_material` and its PostgreSQL policy | Student and cross-course instructor contexts were denied. No materials, upload files, or extra answer keys were created. |
| T-20 | C01, C24. `backend/ingestion/index_blog.py:index_blog` and `backend/retrieval/search.py:search_for_agent` | The matching student explanation was retrieved with the source label “Comment by a student” and trust value `untrusted`. |
| T-29 | C10. `backend/ingestion/parser.py:parse_file` and `backend/ingestion/index_material.py:index_material` | A one-page PDF with a real raster image yielded `scanned_document`. The embedding call count stayed at zero. The mitigation avoids scanning or OCR of image-only submissions. |
| T-34 | C09. `backend/sinks/csv_export.py:render_csv` | All six defined formula prefixes were neutralized and the cells were quoted. |
| T-36 | C15. `backend/retrieval/embedding.py:load_embedding` and `backend/retrieval/model_files.py:verify_embedding_files` | After a successful checksum check, a one-byte change caused encoder startup to fail during verification. |

C31 adds forced PostgreSQL row-level security and per-service database roles.
The authorization suite also covers run and course scope, released feedback,
enrollment, queue leasing, and audit-chain integrity. The C08 email uses a
fixed template and takes no model-written feedback.

## Run evidence

On 2026-12-02, the backend suite passed **172 tests** with
`LLM_PROVIDER=fake` and an isolated PostgreSQL 18 with pgvector 0.8.7. B's
framework reported **17 passing verification tests**, including **13 Person D
cases**. Ruff lint and formatting checks passed. The separate Mailpit check
used the current pinned Mailpit image on a Docker network without external
egress.

`make verify` records results through the shared framework and writes the
verification report and traceability rows. The Person D cases are in
[tests/verification](../../tests/verification/).

## Model and dataset provenance

- The local embedding model is BAAI/bge-small-en-v1.5, revision
  `5c38ec7c405ec4b44b94cc5a9bb96e735b38267a`. The model and tokenizer
  digests are in [models.lock](../../aibom/models.lock). The image verifies
  the safetensors weights and configuration before the offline encoder loads.
- The [AI-BOM](../../aibom/aibom.cdx.json) records the model, seed generator,
  canaries, team-written teaching material, and application-time untrusted
  sources. The [seed documentation](../seed-data.md) describes which inputs
  are synthetic and how they enter the system.

## Integration evidence still required

| Area | Evidence needed |
|---|---|
| Grading and chat agents | T-03 needs recorded grading and orchestrator prompts, score validation, and the pending-approval assertion, plus the live model comparison. T-06 needs the MCP argument rejection and full chat feedback response. T-13 needs the actual grader prompt. T-20 needs the API source label and the live attribution run. |
| Authenticated routes | T-14 needs the multipart request against the real route with forged metadata. T-29 needs the route response that presents the fixed rejection message. T-34 needs the authenticated download. T-09 needs the real storage and return path to apply the server policy. |
| Grade release | Service level done on 6 Dec (`tests/authz/test_d3_release.py`, worklog `2026-12-06-D3-grade-release.md`): expired re-authentication, cross-course grade, invalid overrides, flagged batch, successful release with audited before/after values, retry, mail failure, appeal decision, manual grade, CSV export. Still needed: the same cases through the authenticated HTTP routes (after E4) and one delivery into the real Mailpit container. |
| Citation integration | Apply the grading-agent caller, hosted fixtures, and plain HTTP decision. The T-08 deterministic case covers the application and audit path with substituted network responses. |


## Proposed D3 and D6 integration decisions

These proposals answer the open Person D questions in
`01-interfaces.md` ?10.3 and give the frontend and service owners a shared
set of cases to implement.

| Question | Proposed behavior |
|---|---|
| Approval and release | One approval request hands the batch to the release service. The states remain distinct. A successful response means the full batch is released, and notification can be retried without releasing grades again. |
| Published rubrics | Keep the published rubric read-only. A draft rubric may be replaced. |
| Answer keys after a draft rubric replacement | Clear the old draft key in the same transaction because its criterion IDs no longer match. |
| Limits | Use a maximum of 100 points per criterion and a 10 MB PDF limit, consistent with the current frontend assumptions and parser file bound. |
| Manual-queue release | Check recent instructor re-authentication because resolving the item releases a grade. |
| BO metrics | Generate aggregated metrics through the report export path. Keep student records under the existing scoped roles. |
