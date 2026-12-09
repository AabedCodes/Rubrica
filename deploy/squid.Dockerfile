# Keep the Ubuntu 24.04 Squid image pinned (C16) and apply Canonical's glibc
# fix for USN-9730-1 while the upstream image still ships 2.39-0ubuntu8.12.
FROM ubuntu/squid:6.6-24.04_edge@sha256:d9c34c5ab74c6dd41cf1070d9b4221aac072e67e983527ca2d41512958f77506

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get install --yes --no-install-recommends --only-upgrade libc-bin libc6 \
 && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libc-bin)" ge 2.39-0ubuntu8.13 \
 && dpkg --compare-versions "$(dpkg-query -W -f='${Version}' libc6)" ge 2.39-0ubuntu8.13 \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/*
