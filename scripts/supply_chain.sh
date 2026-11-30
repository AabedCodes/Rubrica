#!/usr/bin/env bash
# Supply-chain scans and SBOM (E8, R11, C14, C16). One script for `make` and CI,
# so local results match the pipeline. Every scanner runs as a container image
# pinned by digest; nothing is installed on the host.
#
#   scripts/supply_chain.sh deps      Trivy + OSV-Scanner over the lockfiles -> scan_gate
#   scripts/supply_chain.sh images    Trivy over every Compose image (fix available) -> scan_gate
#   scripts/supply_chain.sh sbom      CycloneDX for lockfiles and images, merged with the AI-BOM
#   scripts/supply_chain.sh secrets   gitleaks over the full git history
#   scripts/supply_chain.sh all       all of the above
#
# Output goes to build/scan/ and build/sbom/. Exit non-zero if any gate fails.
set -uo pipefail

TRIVY="ghcr.io/aquasecurity/trivy@sha256:8f6bb947dbc528902e11f2f5be52f7b519f6a39d5d148f41166f2040499768fb"     # 0.76.2
OSV="ghcr.io/google/osv-scanner@sha256:a70ffffc2bfd33482953e5d6b64c6fcdb30239717a07b0f0d3ab2859ce3e4cde"       # v2.7.1
GITLEAKS="ghcr.io/gitleaks/gitleaks@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f"   # v8.30.1
COMPOSE=(docker compose -f deploy/docker-compose.yml)
PY="${PYTHON:-python3}"
command -v "$PY" >/dev/null 2>&1 && "$PY" -c "" 2>/dev/null || PY=python

export MSYS_NO_PATHCONV=1  # Git Bash on Windows: don't rewrite /src paths
ROOT="$(pwd)"
if command -v cygpath >/dev/null 2>&1; then ROOT="$(cygpath -w "$ROOT")"; fi
mkdir -p build/scan build/sbom
fail=0

trivy() {
  docker run --rm -v "$ROOT:/src:ro" -v "$ROOT/build:/out" -v rubrica-trivy-cache:/root/.cache \
    -v /var/run/docker.sock:/var/run/docker.sock "$TRIVY" "$@"
}

images() {
  [ -d secrets ] || "$PY" scripts/make_secrets.py >/dev/null
  "${COMPOSE[@]}" config --images | sort -u
}

deps() {
  echo "== deps: Trivy + OSV-Scanner over backend/uv.lock and frontend/package-lock.json"
  trivy fs --quiet --scanners vuln --format json --output /out/scan/trivy-python.json /src/backend/uv.lock
  trivy fs --quiet --scanners vuln --format json --output /out/scan/trivy-npm.json /src/frontend/package-lock.json
  docker run --rm -v "$ROOT:/src:ro" "$OSV" scan source --format json \
    --lockfile /src/backend/uv.lock --lockfile /src/frontend/package-lock.json \
    > build/scan/osv.json 2>/dev/null || true   # exits 1 when it finds anything; the gate decides
  "$PY" scripts/scan_gate.py build/scan/trivy-python.json build/scan/trivy-npm.json build/scan/osv.json || fail=1
}

scan_images() {
  echo "== images: Trivy over every Compose image (High/Critical with a fix available)"
  "${COMPOSE[@]}" build --quiet || { echo "image build failed"; fail=1; return; }
  local reports=()
  while read -r img; do
    [ -n "$img" ] || continue
    local tag="${img//[\/:@]/_}"
    trivy image --quiet --scanners vuln --format json --output "/out/scan/image-${tag}.json" "$img" || fail=1
    reports+=("build/scan/image-${tag}.json")
  done < <(images)
  "$PY" scripts/scan_gate.py --require-fix "${reports[@]}" || fail=1
}

sbom() {
  echo "== sbom: CycloneDX for lockfiles and images, merged with aibom/aibom.cdx.json"
  trivy fs --quiet --format cyclonedx --output /out/sbom/python-lock.cdx.json /src/backend/uv.lock
  trivy fs --quiet --format cyclonedx --output /out/sbom/npm-lock.cdx.json /src/frontend/package-lock.json
  local files=(build/sbom/python-lock.cdx.json build/sbom/npm-lock.cdx.json)
  while read -r img; do
    [ -n "$img" ] || continue
    local tag="${img//[\/:@]/_}"
    docker image inspect "$img" >/dev/null 2>&1 || docker pull -q "$img" >/dev/null
    trivy image --quiet --format cyclonedx --output "/out/sbom/image-${tag}.cdx.json" "$img" || fail=1
    files+=("build/sbom/image-${tag}.cdx.json")
  done < <(images)
  "$PY" scripts/merge_sbom.py build/sbom/rubrica.cdx.json "${files[@]}" || fail=1
}

secrets_scan() {
  echo "== secrets: gitleaks over the full history"
  docker run --rm -v "$ROOT:/repo:ro" -v "$ROOT/build/scan:/out" "$GITLEAKS" git --no-banner --redact --exit-code 1 --config /repo/.gitleaks.toml \
    --report-format json --report-path /out/gitleaks.json /repo || {
    echo "gitleaks: findings (see build/scan/gitleaks.json; values are redacted)"; fail=1; }
}

case "${1:-all}" in
  deps) deps ;;
  images) scan_images ;;
  sbom) sbom ;;
  secrets) secrets_scan ;;
  all) deps; secrets_scan; scan_images; sbom ;;
  *) echo "usage: $0 {deps|images|sbom|secrets|all}"; exit 2 ;;
esac
exit $fail
