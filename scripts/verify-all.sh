#!/usr/bin/env sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"
if [ "$#" -gt 0 ]; then
  exec node scripts/verify-component.mjs "$@"
fi
exec node scripts/verify-repo.mjs --all
