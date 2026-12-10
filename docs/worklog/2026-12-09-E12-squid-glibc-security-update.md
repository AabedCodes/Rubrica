# E12: Patch glibc in the Squid proxy images

- **Author:** A (@NourElghaly)
- **Date finished:** 2026-12-09
- **PR / commits:** #80, branch `A/course-workspace-demo`
- **Threats / controls:** T-17, T-43, C14, C16
- **Feeds report sections:** §3 verification evidence, R11 SBOM, Appendix D remediation log
- **AI assistance:** Codex (GPT-6) diagnosed the CI failure, implemented the image update, and verified the changes.

## What was done

- Added a common Squid build for `edge`, `llm-proxy`, and `web-proxy`. It installs the Ubuntu fix for CVE-2026-136270 in `libc-bin` and `libc6`.
- Recorded the image source and the update in the supply-chain inventory and remediation log.

## How

`deploy/squid.Dockerfile` extends the existing pinned Canonical Ubuntu 24.04 Squid image. APT updates the installed glibc packages from the signed Ubuntu repositories, and the build verifies both versions before clearing package lists. Compose keeps the existing user, network, volume, and proxy configuration for each service. The existing CI image job builds and scans the resulting proxy images.

## Decisions

| Decision | Alternatives considered | Why |
|---|---|---|
| Extend the pinned Squid image with a targeted glibc update | Update the upstream digest or upgrade every OS package | The upstream tag still resolves to the current digest. Updating the two affected packages limits the change to the CI finding. |
| Require version 2.39-0ubuntu8.13 or later | Allow APT to fall back to the installed version | The build fails if a mirror cannot yet supply the fix. The SBOM records the versions served by Ubuntu at build time. |

## Deviations from the plan or `01-interfaces.md`

None.

## Evidence

- The [previous image scan](https://github.com/AabedCodes/Rubrica/actions/runs/48409297903) reported two blocking findings for CVE-2026-136270 in the Squid image. The fixed release is documented in [Ubuntu USN-9730-1](https://ubuntu.com/security/notices/USN-9730-1).
- Local Compose builds succeeded for all three proxies, and the AMD64 build for the CI architecture also succeeded. `dpkg-query` reported 2.39-0ubuntu8.13 for both packages on ARM64 and AMD64. All three Squid configurations parsed under the runtime user with a read-only root filesystem.
- `make lint`, `make pins`, and `RUBRICA_D1_TEST_PORT=55432 make test` passed. The test run reported 118 frontend and 547 backend passes, one network skip, and one existing expected failure.

## Open items

Check the next Canonical Squid rebuild before retiring the build-time update layer.
