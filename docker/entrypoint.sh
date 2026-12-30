#!/bin/sh
set -eu

# Seed demo eval runs on first start so the UI is populated. The seeder is idempotent
# and only runs against the mock provider.
if [ "${SEED_DEMO_DATA:-true}" = "true" ]; then
    python -m evals.seed
fi

exec uvicorn backend.main:create_app --factory --host 0.0.0.0 --port "${PORT:-8000}"
