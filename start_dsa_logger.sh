#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOST="127.0.0.1"
PORT="${DSA_LOGGER_PORT:-8765}"
URL="http://${HOST}:${PORT}"
HEALTH_URL="${URL}/api/state"
LOG_FILE="${BASE_DIR}/data/server.log"

if [ -x "${BASE_DIR}/.venv/bin/python" ]; then
    PYTHON_BIN="${BASE_DIR}/.venv/bin/python"
else
    PYTHON_BIN="python3"
fi

is_server_up() {
    "${PYTHON_BIN}" - "${HEALTH_URL}" <<'PY' >/dev/null 2>&1
import sys, urllib.request
try:
    with urllib.request.urlopen(sys.argv[1], timeout=1.0) as resp:
        sys.exit(0 if resp.status == 200 else 1)
except Exception:
    sys.exit(1)
PY
}

if ! is_server_up; then
    mkdir -p "${BASE_DIR}/data"
    nohup "${PYTHON_BIN}" "${BASE_DIR}/app/server.py" --port "${PORT}" > "${LOG_FILE}" 2>&1 &
    SERVER_PID=$!

    READY=0
    for _ in $(seq 1 50); do
        if is_server_up; then
            READY=1
            break
        fi
        if ! kill -0 "${SERVER_PID}" >/dev/null 2>&1; then
            echo "DSA Logger server failed to start. Check ${LOG_FILE}:" >&2
            cat "${LOG_FILE}" >&2 || true
            exit 1
        fi
        sleep 0.3
    done

    if [ "${READY}" -ne 1 ]; then
        echo "Timed out waiting for DSA Logger at ${HEALTH_URL}. Check ${LOG_FILE}." >&2
        exit 1
    fi
fi

if command -v xdg-open >/dev/null 2>&1; then
    xdg-open "${URL}" >/dev/null 2>&1 &
elif command -v google-chrome >/dev/null 2>&1; then
    google-chrome "${URL}" >/dev/null 2>&1 &
elif command -v chromium >/dev/null 2>&1; then
    chromium "${URL}" >/dev/null 2>&1 &
else
    echo "DSA Atelier Workbench is running at ${URL}"
fi
