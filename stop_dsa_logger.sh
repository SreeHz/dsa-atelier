#!/usr/bin/env bash
set -euo pipefail

BASE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${BASE_DIR}/app/server.py"

PIDS="$(pgrep -f "${TARGET}" || true)"

if [ -z "${PIDS}" ]; then
    echo "DSA Logger server is not running."
    exit 0
fi

echo "Stopping DSA Logger server (PID: ${PIDS//$'\n'/, })..."
kill ${PIDS} 2>/dev/null || true

for _ in $(seq 1 30); do
    if ! pgrep -f "${TARGET}" >/dev/null 2>&1; then
        echo "DSA Logger server stopped cleanly."
        exit 0
    fi
    sleep 0.1
done

REMAINING="$(pgrep -f "${TARGET}" || true)"
if [ -n "${REMAINING}" ]; then
    echo "Force stopping remaining PID(s): ${REMAINING//$'\n'/, }..."
    kill -9 ${REMAINING} 2>/dev/null || true
fi

echo "DSA Logger server stopped."
