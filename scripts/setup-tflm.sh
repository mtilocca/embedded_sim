#!/usr/bin/env bash
# One-time: fetch the TensorFlow Lite Micro Zephyr module (not part of the
# default Zephyr workspace). scripts/build.sh picks it up automatically via
# ZEPHYR_EXTRA_MODULES. Override the location with TFLM_DIR.
#
# Zephyr 4.5-rc1's own CMake glue (zephyr/modules/tflite-micro) does not match
# any single branch of the zephyrproject-rtos/tflite-micro fork, so this script
# combines two of them (revisit when Zephyr 4.5 final is out):
#   * "main"          has the newer TFLM sources the glue lists, but no
#                     zephyr/module.yml and no third_party_static/
#   * "zephyr-v4.4.0" has zephyr/module.yml and third_party_static/ (flatbuffers,
#                     gemmlowp, ruy, kissfft headers) but older sources
# Result: main + module.yml (3 lines, written below) + third_party_static/.
# Both are pinned to exact commits because "main" moves. An existing checkout is
# only completed (missing pieces added), never moved to another commit.
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
main_sha=585369ad71c31e7cebbee836a058d36f05cfa22b   # branch main
static_sha=fcc760af130f3a595b5802cdebcc77461e54f382 # branch zephyr-v4.4.0
fork=https://github.com/zephyrproject-rtos/tflite-micro

if [ -z "${TFLM_DIR:-}" ]; then
  [ -n "${ZEPHYR_BASE:-}" ] || . "$here/scripts/env.sh"
  TFLM_DIR="$(dirname "$ZEPHYR_BASE")/modules/lib/tflite-micro"
fi
dir="$TFLM_DIR"

# fetch_commit <dir> <sha>: shallow checkout of exactly one commit
fetch_commit() {
  git init -q "$1"
  git -C "$1" fetch -q --depth 1 "$fork" "$2"
  git -C "$1" checkout -q --detach FETCH_HEAD
}

if [ ! -d "$dir/.git" ]; then
  fetch_commit "$dir" "$main_sha"
elif [ "$(git -C "$dir" rev-parse HEAD)" != "$main_sha" ]; then
  echo "warning: $dir is not at the pinned commit $main_sha" >&2
fi
if [ ! -f "$dir/zephyr/module.yml" ]; then
  mkdir -p "$dir/zephyr"
  cat > "$dir/zephyr/module.yml" <<'EOF'
name: tflite-micro
build:
  cmake-ext: True
  kconfig-ext: True
EOF
fi
if [ ! -d "$dir/third_party_static" ]; then
  tmp="$(mktemp -d)"
  fetch_commit "$tmp/old" "$static_sha"
  cp -r "$tmp/old/third_party_static" "$dir/third_party_static"
  rm -rf "$tmp"
fi
echo "ok: $dir"
