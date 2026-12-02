# Testing and CI

One script runs everything, locally and in GitHub Actions
([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)):

```bash
scripts/test.sh unit        [cpp|python|web]
scripts/test.sh integration [cpp|app|python]
scripts/test.sh smoke       [native|web|stm32|esp32]
scripts/test.sh all
```

Without the second argument every part of the level runs. Nothing is flashed, and no test
needs a board, Wi-Fi credentials, an installed MQTT broker or the 134 MB CWRU download.

## What is tested

| Level | Part | Where | What it checks | Tests |
|---|---|---|---|---|
| unit | `cpp` | `tests/unit/net` (ztest, native_sim) | JSON payloads (NaN/Inf, overflow), topics, telemetry bus fan-out, copies and drops | 17 |
| unit | `python` | `python/tests/unit` | manifest, windowing, normalisation, train/test load split, quantisation helpers, `.tflite` writer on a random net vs float | 23 |
| unit | `web` | `web/tests` (vitest) + `tsc` | store ingest (dedup, device reboot, status, bad input), WebSocket and MQTT settings, formatting | 35 |
| integration | `cpp` | `tests/integration/bearing_ai`, `.../runner` | the real `bearing_ai` sim with TFLite Micro and the bus (predictions vs ground truth on all 32 replay windows); the real-time runner scheduling the sims (periods, jitter, overruns) | 15 |
| integration | `app` | `tests/integration/app` (pytest) | the whole application on native_sim: MQTT session, last will and reconnect, web UI files, live WebSocket, and on-device probabilities vs LiteRT on the host | 7 |
| integration | `python` | `python/tests/integration` | committed model on the held-out windows (at least 90 % correct, anomaly detection perfect), ONNX / `net.pt` / `.tflite` agree, `model_data.cc/.h` in sync; train, export, evaluate and generate on synthetic data | 8 |
| smoke | `web` | | the bundle builds (`index.html`, `app.js`, `app.css`) | |
| smoke | `native` | `tests/smoke/native_sim.conf` | the app boots on native_sim: every sim initialises, the model loads, 100 periods without overrun, no error logs | |
| smoke | `stm32`, `esp32` | `scripts/build.sh` | both firmware images cross-build | |

## Running locally

**Zephyr parts** (`cpp`, `app`, `native`, `stm32`, `esp32`). `scripts/env.sh` sources
`$ZEPHYR_WORKSPACE/env.sh` (default `~/zephyrproject`); without that file it expects
`ZEPHYR_BASE` to be set and `west` on the path. TFLite Micro is needed once
(`scripts/setup-tflm.sh`). native_sim runs on Linux only and uses the host `gcc`; only
the board builds need the Zephyr SDK (and, for the ESP32,
`west blobs fetch hal_espressif`).

To get the same pinned workspace CI uses, in a Python venv of its own:

```bash
python3 -m venv ~/zephyr-ci-venv && . ~/zephyr-ci-venv/bin/activate
scripts/ci/setup-zephyr.sh ~/zephyr-ci
export ZEPHYR_BASE=~/zephyr-ci/zephyr ZEPHYR_WORKSPACE=~/zephyr-ci ZEPHYR_TOOLCHAIN_VARIANT=host
```

**Python** (Python 3.12). The `app` tests use this environment too:

```bash
python3 -m venv python/.venv
python/.venv/bin/pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu
python/.venv/bin/pip install -r python/requirements-test.txt
```

Set `PYTHON` to use another interpreter.

**Web** (Node 18 or newer): the script runs `npm ci` if `web/node_modules` is missing.

Build output and logs go to `build/test/` (twister reports in `build/test/twister-*`).
The `app` tests listen on loopback ports 18831 (MQTT) and 18080 (HTTP).

## CI jobs

Runs on pushes to `master` and `ci/**`, and on pull requests.

| Job | Command |
|---|---|
| Unit / C++ (ztest on native_sim) | `scripts/test.sh unit cpp` |
| Unit / Python (pytest) | `scripts/test.sh unit python` |
| Unit / Web (typecheck + vitest) | `scripts/test.sh unit web` |
| Integration / C++ (ztest on native_sim) | `scripts/test.sh integration cpp` |
| Integration / App on native_sim with MQTT + web client | `scripts/test.sh integration app` |
| Integration / Python (committed model + training pipeline) | `scripts/test.sh integration python` |
| Smoke / Web bundle build | `scripts/test.sh smoke web` |
| Smoke / Boot on native_sim | `scripts/test.sh smoke native` |
| Smoke / Firmware build (stm32), (esp32) | `scripts/test.sh smoke web`, then `smoke stm32` / `smoke esp32` |

Zephyr, its modules and TFLite Micro are pinned to exact commits in
`scripts/ci/setup-zephyr.sh` and `scripts/setup-tflm.sh`. The workspace, the SDK, compiler
output and package downloads are cached. The firmware images are attached to the run as
artifacts (built without `secrets.conf`, so they hold no Wi-Fi credentials).

## Adding tests

* C++: a directory with `testcase.yaml` under `tests/unit/` or `tests/integration/`;
  twister finds it. Twister builds with warnings as errors.
* Python: `python/tests/unit/` or `python/tests/integration/`.
* Web: `web/tests/*.test.ts`.

## Not covered

Real hardware: Wi-Fi association, the ST67W611M1 and ESP32 drivers, CMSIS-NN kernels
(native_sim uses TFLite Micro's reference kernels) and real-time behaviour on the MCUs.
Inference time reads 0 on native_sim, where simulated time does not advance while code
runs. The window bank can only be regenerated with the dataset, so CI checks its layout
and the model's results on it, not its contents.
