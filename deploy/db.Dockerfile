# Database image (D1-D11): pinned pgvector base plus Debian security updates (E12).
#
# Upstream pgvector/postgres images lag Debian's security fixes: the newest
# 0.8.7-pg18 build still had 33 High/Critical findings with fixes available
# (scan of 29 Nov). Applying the security updates at build time removes them.
# Trade-off: the upgraded packages are whatever Debian ships on the build day,
# so the base digest is pinned but this layer isn't byte-reproducible; the
# SBOM job records the exact package versions of every build.
FROM pgvector/pgvector:0.8.7-pg18@sha256:38681dc6eaf55308e2a4c6de392d131652dcfac70e1263e35cd9b5ea3fe39782

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get upgrade --yes --no-install-recommends \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/* \
 && rm -f /usr/local/bin/gosu

# gosu (a Go binary with an old Go stdlib: 4 High findings) only drops root in
# the entrypoint. Compose starts this container as user 999, so the entrypoint
# never calls it; removing it removes the findings and one setuid-style helper.
