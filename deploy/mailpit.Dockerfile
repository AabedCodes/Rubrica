# Mailpit image (E5): pinned upstream release plus Alpine security updates (E12).
#
# Upstream Mailpit lags Alpine's fixes: the newest release, v1.34.1 (30 Nov),
# still ships busybox 1.37.0-r31 (CVE-2026-140044) and OpenSSL 3.5.9-r1
# (CVE-2026-107494, CVE-2026-124709), all High with fixes in Alpine (scan of
# 5 Dec). Same trade-off as db.Dockerfile: the base digest is pinned, the
# upgrade layer is whatever Alpine ships on the build day, and the SBOM job
# records the exact package versions of every build.
FROM axllent/mailpit:v1.34.1@sha256:1c0beb8db617aa61841cfcbb166529a6c246f606059038e3b0bf08d609fbfb3d

RUN apk upgrade --no-cache
