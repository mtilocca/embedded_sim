#!/usr/bin/env bash
# The one entry point for tests, used locally and by CI (see docs/testing.md).
#
#   scripts/test.sh unit        [cpp|python|web]
#   scripts/test.sh integration [cpp|app|python]
#   scripts/test.sh smoke       [native|web|stm32|esp32]
#   scripts/test.sh all
#
# Without the second argument every part of that level runs. Nothing is flashed.
# Environment: ZEPHYR_WORKSPACE / ZEPHYR_BASE (scripts/env.sh), TFLM_DIR,
# PYTHON (interpreter for the python/ tests, default python/.venv).
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
out="$here/build/test"

usage() { sed -n '4,7s/^# *//p' "$0" >&2; exit 2; }
step() { printf '\n=== %s ===\n' "$*"; }

# Run a command inside the Zephyr environment (in a subshell, so that its venv
# does not leak into the python/ or web tests).
zephyr() (
  . "$here/scripts/env.sh"
  export TFLM_DIR="${TFLM_DIR:-$(dirname "$ZEPHYR_BASE")/modules/lib/tflite-micro}"
  cd "$here"
  "$@"
)

need_tflm() {
  [ -f "$TFLM_DIR/zephyr/module.yml" ] ||
    { echo "TFLite Micro not found at $TFLM_DIR: run scripts/setup-tflm.sh" >&2; exit 1; }
}

twister_run() { # <unit|integration>
  need_tflm
  west twister -T "tests/$1" -p native_sim/native/64 -O "$out/twister-$1" --clobber-output \
    --inline-logs -x=ZEPHYR_EXTRA_MODULES="$TFLM_DIR"
}

native_app() { # <build dir> <extra conf>
  need_tflm
  west build -p auto -b native_sim/native/64 -d "$1" "$here" -- \
    -DEXTRA_CONF_FILE="$2" -DZEPHYR_EXTRA_MODULES="$TFLM_DIR"
}

# python/ tests and the app test's harness; PYTHONPATH is cleared so that
# system-wide packages (e.g. a sourced ROS install) cannot leak in.
py() {
  local python="${PYTHON:-}"
  if [ -z "$python" ]; then
    python="$here/python/.venv/bin/python"
    [ -x "$python" ] || python=python3
  fi
  (cd "$here/python" && env -u PYTHONPATH PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 "$python" -m pytest "$@")
}

web_deps() { [ -d "$here/web/node_modules" ] || (cd "$here/web" && npm ci); }

unit_cpp() { step "unit: C++ (ztest, native_sim)"; zephyr twister_run unit; }
unit_python() { step "unit: python"; py tests/unit; }
unit_web() {
  step "unit: web (typecheck + vitest)"
  web_deps
  (cd "$here/web" && npm run typecheck && npm test)
}

integration_cpp() { step "integration: C++ (ztest, native_sim)"; zephyr twister_run integration; }
integration_app() {
  step "integration: whole app on native_sim <-> MQTT broker + web client"
  zephyr native_app "$out/app-e2e" "$here/tests/integration/app/native_sim.conf"
  APP_EXE="$out/app-e2e/zephyr/zephyr.exe" py -c pytest.ini --rootdir=. ../tests/integration/app
}
integration_python() { step "integration: python (committed model + training pipeline)"; py tests/integration; }

smoke_native() {
  step "smoke: boot the app on native_sim"
  zephyr native_app "$out/app-smoke" "$here/tests/smoke/native_sim.conf"
  local log="$out/app-smoke/boot.log" line missing=0
  timeout 120 "$out/app-smoke/zephyr/zephyr.exe" -no-rt -stop_at=12 -no-color >"$log" 2>&1 ||
    { cat "$log"; echo "app exited with an error" >&2; return 1; }
  cat "$log"
  for line in \
    'main: embedded_sim on native_sim' \
    'init sensors: 0' 'init scada: 0' 'init robotics: 0' 'init pumps: 0' \
    'sim_bearing_ai: model [0-9]+ B, arena used [0-9]+ of [0-9]+ B' \
    'init bearing_ai: 0' \
    'rt: sensors +T=100ms runs=100 over=0' \
    'rt: bearing_ai +T=100ms runs=100 over=0'; do
    grep -qE "$line" "$log" || { echo "MISSING log line: $line" >&2; missing=1; }
  done
  if grep -q '<err>' "$log"; then echo "error in the boot log" >&2; missing=1; fi
  [ "$missing" = 0 ] && echo "smoke native: ok"
}

smoke_web() {
  step "smoke: web bundle"
  web_deps
  "$here/scripts/web-build.sh"
  local f
  for f in index.html app.js app.css; do
    [ -s "$here/web/dist/$f" ] || { echo "web/dist/$f missing" >&2; return 1; }
  done
}

smoke_firmware() { # <stm32|esp32>
  step "smoke: firmware cross-build ($1)"
  zephyr firmware_build "$1"
}
firmware_build() {
  [ "$1" = stm32 ] && need_tflm # the AI sim is enabled on this board
  "$here/scripts/build.sh" "$1" -p auto
  [ -s "$here/build/$1/zephyr/zephyr.elf" ]
}

level="${1:-}"
part="${2:-}"
case "$level:$part" in
  unit:) unit_cpp; unit_python; unit_web ;;
  unit:cpp | unit:python | unit:web) "unit_$part" ;;
  integration:) integration_cpp; integration_app; integration_python ;;
  integration:cpp | integration:app | integration:python) "integration_$part" ;;
  smoke:) smoke_web; smoke_native; smoke_firmware stm32; smoke_firmware esp32 ;;
  smoke:native | smoke:web) "smoke_$part" ;;
  smoke:stm32 | smoke:esp32) smoke_firmware "$part" ;;
  all:) "$0" unit; "$0" integration; "$0" smoke ;;
  *) usage ;;
esac
