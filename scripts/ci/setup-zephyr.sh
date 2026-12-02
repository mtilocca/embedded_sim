#!/usr/bin/env bash
# Create a minimal, pinned Zephyr workspace (used by CI; works locally too).
#   scripts/ci/setup-zephyr.sh <workspace-dir>
# Needs git, cmake, ninja, and a Python (ideally a venv) that may pip install.
# Contains Zephyr at a fixed commit, only the modules this project builds
# against (at the revisions that commit's west.yml names) and TFLite Micro.
# The Zephyr SDK (only needed for the board cross-builds) is not installed here.
set -euo pipefail
here="$(cd "$(dirname "$0")/../.." && pwd)"
zephyr_sha=87a40fa6068d12d14a7a3521c3d12925da2cc37e # 4.5.0-rc1 development tree
modules=(cmsis cmsis_6 cmsis-nn cmsis-dsp hal_stm32 hal_espressif hal_xtensa picolibc mbedtls tf-psa-crypto)

ws="${1:?workspace directory}"
mkdir -p "$ws"
ws="$(cd "$ws" && pwd)"

if [ ! -d "$ws/zephyr/.git" ]; then
  git init -q "$ws/zephyr"
  git -C "$ws/zephyr" fetch -q --depth 1 https://github.com/zephyrproject-rtos/zephyr "$zephyr_sha"
  git -C "$ws/zephyr" checkout -q --detach FETCH_HEAD
fi

python -m pip install -q west
(
  cd "$ws"
  [ -d .west ] || west init -l zephyr
  west update --narrow -o=--depth=1 "${modules[@]}"
  python -m pip install -q \
    -r zephyr/scripts/requirements-base.txt \
    -r zephyr/scripts/requirements-build-test.txt \
    -r zephyr/scripts/requirements-run-test.txt \
    -r modules/hal/espressif/zephyr/requirements.txt
  west blobs fetch hal_espressif # Wi-Fi libraries of the ESP32 build
)

TFLM_DIR="$ws/modules/lib/tflite-micro" "$here/scripts/setup-tflm.sh"
echo "Zephyr workspace ready: export ZEPHYR_BASE=$ws/zephyr"
