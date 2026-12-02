# shellcheck shell=bash
# source scripts/env.sh
# Local setup: a workspace with its own env.sh (default $HOME/zephyrproject,
# override with ZEPHYR_WORKSPACE). In CI (or an already prepared shell) there is
# no env.sh: ZEPHYR_BASE and west are expected to be set up already.
ZEPHYR_WORKSPACE="${ZEPHYR_WORKSPACE:-$HOME/zephyrproject}"
if [ -f "$ZEPHYR_WORKSPACE/env.sh" ]; then
  source "$ZEPHYR_WORKSPACE/env.sh"
elif [ -z "${ZEPHYR_BASE:-}" ]; then
  echo "no Zephyr: neither $ZEPHYR_WORKSPACE/env.sh nor ZEPHYR_BASE (see docs/testing.md)" >&2
  return 1 2>/dev/null || exit 1
fi
export SIM_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
