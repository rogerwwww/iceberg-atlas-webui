#!/usr/bin/env bash
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$REPO_DIR" || exit 1
mkdir -p "$REPO_DIR/var/atlas" "$REPO_DIR/var/jobs"
export FLASK_SECRET_KEY="${FLASK_SECRET_KEY:-local-debug-only}"
export MSPRED_ATLAS_DIR="${MSPRED_ATLAS_DIR:-$REPO_DIR/var/atlas}"
if [ -n "${GLACIER_ATLAS_DIR:-}" ]; then
    export GLACIER_ATLAS_DIR
fi
if [ -n "${GLACIER_ATLAS_DIR_NIST:-}" ]; then
    export GLACIER_ATLAS_DIR_NIST
fi
export MSPRED_JOB_DIR="${MSPRED_JOB_DIR:-$REPO_DIR/var/jobs}"
export ICEBERG_USERS_FILE="${ICEBERG_USERS_FILE:-$REPO_DIR/var/users.yaml}"
export ICEBERG_CONTACT_EMAIL="${ICEBERG_CONTACT_EMAIL:-local-debug@example.test}"
exec "${PYTHON:-python}" -m flask --app webui.app run --debug --no-reload --host=127.0.0.1 --port=4285
