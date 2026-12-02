<p align="center">
  <img src="docs/img/logo.svg" width="190" alt="embedded_sim logo: a microcontroller chip holding a small neural network above a vibration signal">
</p>

<h1 align="center">embedded_sim</h1>

<p align="center">
  <a href="https://github.com/mtilocca/embedded_sim/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/mtilocca/embedded_sim/ci.yml?logo=github&label=CI"></a>
  <a href="docs/"><img alt="docs" src="https://img.shields.io/badge/docs-Markdown-2e7d32"></a>
  <img alt="C++" src="https://img.shields.io/badge/C%2B%2B-17-d2691e">
  <img alt="TypeScript" src="https://img.shields.io/badge/web%20UI-TypeScript%20%C2%B7%20Vite-0277bd">
  <br>
  <img alt="Zephyr" src="https://img.shields.io/badge/Zephyr-4.5.0--rc1-7b1fa2">
  <img alt="MCU" src="https://img.shields.io/badge/MCU-STM32U575%20%C2%B7%20ESP32-0277bd">
  <img alt="Wi-Fi" src="https://img.shields.io/badge/Wi--Fi-ST67W611M1%20%C2%B7%20native-558b2f">
  <img alt="telemetry" src="https://img.shields.io/badge/telemetry-MQTT%20%C2%B7%20WebSocket-455a64">
  <br>
  <img alt="AI" src="https://img.shields.io/badge/AI-TFLite%20Micro%20%C2%B7%20CMSIS--NN-d2691e">
  <img alt="model" src="https://img.shields.io/badge/model-int8%20CNN%20%C2%B7%209%20KB-7b1fa2">
  <img alt="inference" src="https://img.shields.io/badge/inference-6.3%20ms%20on%20STM32U575-558b2f">
  <img alt="accuracy" src="https://img.shields.io/badge/accuracy-94.9%25%20held--out%20load-f9a825">
  <img alt="stage" src="https://img.shields.io/badge/stage-research%20preview-f9a825">
</p>

<p align="center"><b>Real-time device simulation with embedded AI: one Zephyr C++ application on STM32 and ESP32 that serves its own web UI and streams telemetry over MQTT and WebSocket.</b></p>

embedded_sim runs simulation modules in real wall-clock time on a microcontroller, each in its own periodic
thread, and publishes what they measure. The web UI is stored **inside the firmware**, so a flashed board shows
live data without a server. On the STM32U5, the `bearing_ai` simulation replays real vibration recordings and
classifies bearing condition **on the chip** with an int8 CNN trained in [`python/`](python/README.md).
Think "a field device with a neural network, simulated on a development board".

> [!NOTE]
> **Research preview.** Wi-Fi, the real-time core, MQTT, the web UI and the bearing AI have been run on real
> boards. The `scada`, `robotics` and `pumps` simulations are empty skeletons, and `sensors` emits a placeholder
> signal. There is no TLS or login: use it on an isolated LAN only. See [Verification status](#verification-status).

**Author:** Mario Tilocca &nbsp;·&nbsp; **[Full documentation →](docs/)**

---

## Why embedded_sim

- **One source tree, two boards.** Application code is shared; what differs between the STM32 and the ESP32 lives in Zephyr's board support and a small `boards/<board>.conf` fragment (see [portability](docs/architecture.md#11-portability)). The AI simulation is the exception: it runs on the STM32 only.
- **Real time, not simulated time.** Each simulation runs on drift-free absolute deadlines; jitter, execution time and overruns are measured on the target and published.
- **The board is the server.** HTTP, live WebSocket and the UI come from the firmware; MQTT to a broker is there for history and dashboards.
- **Embedded AI, end to end.** Dataset, training, int8 export, generated C sources, on-device inference and a live UI tab are all in this repository.
- **Small and inspectable.** The model uses three TFLite operators, and the [walkthrough](docs/embedded-ai.md) records each design choice and what went wrong.

---

## Key Capabilities

- ✅ **Real-time core** — one periodic thread per simulation, drift-free deadlines, missed deadlines skipped and counted
- ✅ **Two targets** — NUCLEO-U575ZI-Q with X-NUCLEO-67W61M1 (Wi-Fi coprocessor over SPI) and ESP32-DevKitC (native Wi-Fi)
- ✅ **Telemetry bus** — simulations publish once; the MQTT and WebSocket sinks each get a copy without blocking them
- ✅ **MQTT client** — username/password, auto-reconnect, retained status and Last Will
- ✅ **Device-hosted web UI** — Overview, Charts, Bearing AI, Real-time, Console and Settings tabs, embedded gzip files in flash
- ✅ **Live WebSocket** — up to 4 viewers; MQTT over WebSocket as an optional second source
- ✅ **Bearing condition AI (STM32U5)** — int8 1-D CNN on TensorFlow Lite Micro with CMSIS-NN kernels, fault type and anomaly score
- ✅ **Reproducible ML pipeline** — PyTorch training, ONNX and int8 `.tflite` export, evaluation figures, generated firmware sources
- ✅ **Kconfig-selected simulations** — add a module by implementing one C++ interface
- ✅ **Secrets kept out of git** — Wi-Fi and MQTT credentials live in a gitignored `secrets.conf`

| Target | Board | Wi-Fi | Static IP | Device id |
|--------|-------|-------|-----------|-----------|
| `stm32` | NUCLEO-U575ZI-Q + X-NUCLEO-67W61M1 shield | ST67W611M1 coprocessor over SPI | 192.168.1.45 | `stm32-01` |
| `esp32` | ESP32-DevKitC (procpu) | native on-chip Wi-Fi | 192.168.1.44 | `esp32-01` |

```mermaid
flowchart LR
    subgraph MCU["Board: STM32 or ESP32"]
        sims["Simulations<br/>periodic RT threads"] --> bus["Telemetry bus"]
        bus --> mqttc["MQTT client"]
        bus --> ws["WebSocket"]
        http["HTTP server<br/>UI files in flash"]
    end
    mqttc --> broker[("MQTT broker")]
    ws --> browser["Browser UI"]
    http --> browser
    broker -. "optional: MQTT over WebSocket" .-> browser
```

![Overview tab of the web UI](docs/img/ui-overview.png)

More diagrams: [docs/architecture.md](docs/architecture.md). Every tab: [UI tour](docs/web.md#tour-of-the-ui).

---

## Embedded AI: bearing condition on the STM32U5

A scripted machine cycles through healthy, inner-race, ball and outer-race bearing conditions. Every 100 ms the
`bearing_ai` simulation replays a recorded accelerometer window (the board has no accelerometer), normalises it
and classifies it on the microcontroller. Class probabilities, an anomaly score (`1 - P(normal)`), the ground
truth and the inference time go out through the normal telemetry bus.

![Bearing AI tab running live on the NUCLEO-U575ZI-Q](docs/img/ui-bearing-ai-dark.png)

```mermaid
flowchart LR
    subgraph PC["python/ (offline)"]
        ds["CWRU bearing data<br/>12 kHz accelerometer"] --> tr["train.py<br/>PyTorch 1-D CNN"]
        tr --> ex["export.py<br/>ONNX + int8 .tflite"]
        ex --> ev["evaluate.py<br/>tables + figures"]
        ex --> gf["gen_firmware.py<br/>C array + replay windows"]
    end
    gf --> src["sims/bearing_ai/gen/"]
    subgraph MCU["STM32U575 (online)"]
        src --> bank["window replay<br/>(held-out load)"] --> pre["z-score +<br/>int8 quantise"] --> tflm["TFLite Micro<br/>CONV x3, MEAN, FC"] --> bus["telemetry bus"]
    end
    bus --> ui["Bearing AI tab<br/>MQTT / WebSocket"]
```

| Result (held-out 3 hp motor load, never seen in training) | Value |
|---|---|
| Anomaly detection AUROC (healthy vs any fault) | 1.000 |
| Fault-type accuracy, int8 model | 94.9 % (float32: 95.4 %) |
| Weakest class | inner race: 79 % recall (the rest mostly called `ball`) |
| Model | 5,548 parameters, 183 k MACs, 9 KB int8 (9,008 bytes) |
| On the STM32U575 | 6.3 ms per inference, 4 KiB tensor arena in use |
| Whole firmware on the STM32U575 | 445 KB flash (21 %), 177 KB RAM (23 %) |

Methodology, confusion matrix, ROC and caveats: [python/README.md](python/README.md).
How it was built, step by step: [docs/embedded-ai.md](docs/embedded-ai.md).

---

## Verification status

| Area | Status |
|------|--------|
| Wi-Fi with static IPs, real-time core, MQTT, web UI and WebSocket | run on both boards |
| Bearing AI inference and its UI tab | run on the NUCLEO-U575ZI-Q; not available on the ESP32 |
| Model accuracy | evaluated on a PC on the held-out 3 hp load; the int8 and float32 models agree on 99.45 % of windows |
| Model on other machines, sensors or unseen fault sizes | **not tested**: CWRU is a clean lab benchmark |
| `scada`, `robotics`, `pumps` | empty skeletons |
| TLS, login, secure boot, OTA | not built |

This is a demonstration of the on-device pipeline, not a validated maintenance product. How the automated unit,
smoke and integration tests work, and what they cover, is described in [docs/testing.md](docs/testing.md).

---

## Quick Start

You need a Zephyr 4.5.0-rc1 workspace in `~/zephyrproject`, the Zephyr SDK, Node.js 18 or newer and the flashing
tool for your board. Details are in [docs/building.md](docs/building.md).

> [!WARNING]
> On the STM32, the Wi-Fi shield first needs a one-time coprocessor firmware flash that **permanently locks the
> module**. Read [docs/stm32-wifi.md](docs/stm32-wifi.md) before doing it.

```bash
git clone https://github.com/mtilocca/embedded_sim.git && cd embedded_sim

# Wi-Fi and MQTT credentials (gitignored)
cp secrets.conf.example secrets.conf && chmod 600 secrets.conf   # then edit it

scripts/setup-tflm.sh               # once, STM32 only: fetch TensorFlow Lite Micro
scripts/web-build.sh                # frontend -> web/dist, embedded at the next firmware build
scripts/build.sh stm32 -p always    # or: esp32
scripts/flash.sh stm32
scripts/monitor.sh stm32            # serial console, 115200
# open http://192.168.1.45/         (esp32: http://192.168.1.44/)
```

The IP addresses and the MQTT broker address (`192.168.1.147`) are defaults for the author's LAN; override them
for yours ([configuration](docs/building.md#configuration-kconfig)). Something not working? See
[troubleshooting](docs/troubleshooting.md).

Tests (see [docs/testing.md](docs/testing.md)):

```bash
scripts/test.sh unit                # or: smoke | integration | all
```

---

## Repository Layout

```
core/          # Simulation interface, registry, real-time runner
net/           # Wi-Fi, telemetry bus, MQTT client, HTTP + WebSocket
sims/          # Simulation modules (sensors, bearing_ai, webserver; scada/robotics/pumps skeletons)
web/           # TypeScript + Vite dashboard, embedded in the firmware
python/        # Bearing model: data, training, evaluation, int8 export
boards/        # Per-board Kconfig fragments
scripts/       # Setup, build, flash, monitor, web and test scripts
tests/         # Automated tests
docs/          # Documentation
```

| Document | Contents |
|----------|----------|
| [Architecture](docs/architecture.md) | diagrams: data path, boot, real-time core, threads, portability, memory |
| [Building](docs/building.md) | prerequisites, build and flash, Kconfig options, adding a simulation |
| [Troubleshooting](docs/troubleshooting.md) | symptoms and causes |
| [STM32 Wi-Fi](docs/stm32-wifi.md) | one-time coprocessor firmware setup |
| [MQTT](docs/mqtt.md) · [Web UI](docs/web.md) | topic and payload convention, WebSocket protocol, UI tour |
| [Embedded AI](docs/embedded-ai.md) · [ML pipeline](python/README.md) | how the model was built, and its results |
| [Testing](docs/testing.md) | test levels and CI |
| [Roadmap](docs/roadmap.md) | proposed next steps and open questions |

---

## Roadmap

### Completed
- [x] Wi-Fi on both boards with static IPs, secrets kept out of git
- [x] Real-time core with jitter and overrun statistics
- [x] Telemetry bus, MQTT client and topic convention
- [x] Device-hosted web UI with live WebSocket
- [x] Embedded AI: bearing-condition CNN on TensorFlow Lite Micro (STM32U5)
- [x] Unit, smoke and integration test levels with a CI workflow ([docs/testing.md](docs/testing.md))

### Next
- [ ] Input-processing codegen (`utils/`): Modbus list to YAML and C++ header
- [ ] Real simulation models, pumps first
- [ ] Telegraf to InfluxDB to Grafana pipeline
- [ ] UI-to-device commands (`/set`)
- [ ] TLS (MQTTS, HTTPS, WSS)
- [ ] Secure boot and OTA updates

Order, reasoning and open questions: [docs/roadmap.md](docs/roadmap.md).
