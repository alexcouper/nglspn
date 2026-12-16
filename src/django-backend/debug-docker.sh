#!/bin/bash
# Usage: ./debug-docker.sh <image-id>
# Fill in PUSH_URL and TOKEN below before running.
#
# The image runs gunicorn, which refuses to start without Kenni
# (gunicorn.conf.py, on_starting). Fill in the KENNI_* values below, or export
# them before running.

PUSH_URL=""
TOKEN=""

KENNI_ISSUER="${KENNI_ISSUER:-}"
KENNI_CLIENT_ID="${KENNI_CLIENT_ID:-}"
KENNI_CLIENT_SECRET="${KENNI_CLIENT_SECRET:-}"
KENNI_REDIRECT_URI="${KENNI_REDIRECT_URI:-http://localhost:3000/verify-identity/callback}"

IMAGE="${1:?Usage: ./debug-docker.sh <image-id>}"

if [ -z "$KENNI_ISSUER" ] || [ -z "$KENNI_CLIENT_ID" ] || [ -z "$KENNI_CLIENT_SECRET" ]; then
    echo "debug-docker.sh: set KENNI_ISSUER, KENNI_CLIENT_ID and KENNI_CLIENT_SECRET;" \
        "the production image will not start without them." >&2
    exit 1
fi

exec docker run --rm \
    -e COCKPIT_LOGS_PUSH_URL="${PUSH_URL}" \
    -e COCKPIT_TOKEN="${TOKEN}" \
    -e OTEL_EXPORTER_OTLP_ENDPOINT="https://traces.cockpit.fr-par.scw.cloud" \
    -e OTEL_EXPORTER_OTLP_HEADERS="X-Token=${TOKEN}" \
    -e OTEL_SERVICE_NAME="debug-backend" \
    -e KENNI_ISSUER="${KENNI_ISSUER}" \
    -e KENNI_CLIENT_ID="${KENNI_CLIENT_ID}" \
    -e KENNI_CLIENT_SECRET="${KENNI_CLIENT_SECRET}" \
    -e KENNI_REDIRECT_URI="${KENNI_REDIRECT_URI}" \
    -e DEBUG=True \
    -p 8000:8000 \
    "$IMAGE"
