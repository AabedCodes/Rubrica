FROM axllent/mailpit:v1.33.1@sha256:aef2aacc11f075ec0fb6874275ee4a421e688e11a96ebb296134d1735c7761ce

# E12 / C14: refresh Alpine packages for the BusyBox and OpenSSL fixes.
# The base is pinned and the security updates follow the Alpine repository
# at build time. The generated SBOM records the resulting package versions.
RUN apk upgrade --no-cache
