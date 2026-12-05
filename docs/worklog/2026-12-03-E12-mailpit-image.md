# E12 Mailpit image security updates

- **Author** D (@mahashakshuki)
- **Date finished** 2026-12-03
- **PR / commits** #46
- **Threats / controls** T-16, T-18, C14, C16
- **Feeds report sections** §4.4 and §5.2
- **AI assistance** Codex diagnosed the CI failures, added the Mailpit build, and ran the scans and smoke checks.

## What was done

- Compose builds Mailpit from the existing pinned v1.33.1 image and applies Alpine package updates.
- Trivy reported seven fixable High findings before the build and zero afterward.

## How

`deploy/mailpit.Dockerfile` refreshes the base image's Alpine packages at build time. Compose retains the existing Mailpit user, service configuration, health check, and network. The image scan and SBOM steps pick up the resulting image through the Compose image list.

## Decisions

| Decision | Alternatives considered | Why |
| --- | --- | --- |
| Keep the current Mailpit digest and update its Alpine packages | Bump to upstream v1.34.1 | Both upstream digests had the same seven findings. A build-time update follows the pattern used by the backend and database images. The SBOM records the installed versions. |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- PR #46 run 46928323624 passed D10 backend and database verification and failed the image gate.
- The patched image installed BusyBox `1.37.0-r32` and OpenSSL libraries `3.5.10-r0`, clearing CVE-2026-140044, CVE-2026-107494, and CVE-2026-124709.
- The pinned Trivy scanner and `scripts/scan_gate.py --require-fix` passed over all 14 distinct Compose image references locally.
- Mailpit ran with the configured non-root user and read-only root filesystem, accepted a synthetic SMTP message, and returned the expected recipient and subject through the API.
- Local pin check, Python lint, frontend lint, and type checking passed. Pytest reported 171 passed and one network test skipped. Vitest reported 113 passed.

## Open items

- GitHub CI will verify the combined changes when the branch is updated.
- Build-time package versions track the Alpine repository. Identical base digests can produce different updated layers on later build dates.
