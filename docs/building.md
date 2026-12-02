# Building, flashing and configuring

Related: [troubleshooting](troubleshooting.md) · [STM32 Wi-Fi setup](stm32-wifi.md) ·
[architecture](architecture.md) · [testing](testing.md)

## Targets

| Target | Board | Wi-Fi | Static IP | Device id |
|--------|-------|-------|-----------|-----------|
| `stm32` | NUCLEO-U575ZI-Q + X-NUCLEO-67W61M1 shield (`nucleo_u575zi_q`) | ST67W611M1 coprocessor over SPI | 192.168.1.45 | `stm32-01` |
| `esp32` | ESP32-DevKitC (`esp32_devkitc/esp32/procpu`) | native on-chip Wi-Fi | 192.168.1.44 | `esp32-01` |

Both radios are 2.4 GHz only, so the access point must broadcast the SSID on that band.

## Prerequisites

| Need | Detail |
|------|--------|
| Zephyr workspace | developed against Zephyr 4.5.0-rc1. `scripts/env.sh` sources `env.sh` from `~/zephyrproject` (override with `ZEPHYR_WORKSPACE`); without that file, `ZEPHYR_BASE` and `west` must already be set up |
| Toolchain | the Zephyr SDK and `west` |
| Flashing | `pyocd` (STM32) or the ESP32 tooling used by `west flash` |
| Frontend | Node.js 18 or newer and npm (`sudo apt install -y nodejs npm`) |
| STM32 Wi-Fi | the one-time coprocessor firmware, see [stm32-wifi.md](stm32-wifi.md) (permanently locks the module) |
| STM32 AI simulation | TensorFlow Lite Micro, fetched once with `scripts/setup-tflm.sh` |

## Build, flash, monitor

```sh
cp secrets.conf.example secrets.conf      # edit SSID/PSK + MQTT user/password
chmod 600 secrets.conf
scripts/setup-tflm.sh                     # once, STM32 only
scripts/web-build.sh                      # frontend -> web/dist
scripts/build.sh stm32 -p always          # or: esp32
scripts/flash.sh stm32                    # STM32 via pyocd, ESP32 via west flash
scripts/monitor.sh stm32                  # serial console, 115200 (/dev/ttyACM0, esp32: /dev/ttyUSB0)
# open http://192.168.1.45/  (esp32: 192.168.1.44)
```

`secrets.conf` is passed to the build as an extra Kconfig file and is gitignored. Keep it
out of version control. Being git-ignored, it is also missing from fresh clones and new
worktrees.

| Script | What it does |
|--------|--------------|
| `scripts/setup-tflm.sh` | fetches the TFLite Micro Zephyr module (location override: `TFLM_DIR`); see [why it is needed](embedded-ai.md#getting-tflm-into-the-build-the-painful-part) |
| `scripts/web-build.sh` | builds `web/dist`; it is embedded at the next firmware build. Without it the firmware embeds the small `web/fallback` page |
| `scripts/web-dev.sh [device-ip]` | live-reload UI development against a real board |
| `scripts/build.sh <stm32\|esp32> [west args]` | `west build` into `build/<target>`; adds the shield, `secrets.conf` and the TFLM module when present |
| `scripts/flash.sh <stm32\|esp32>` | flashes the built image |
| `scripts/monitor.sh <stm32\|esp32>` | serial console |
| `scripts/test.sh <unit\|smoke\|integration\|all>` | tests, see [testing.md](testing.md) |

The ML pipeline has its own instructions in [python/README.md](../python/README.md#reproduce).
The generated firmware sources are committed, so building the firmware does not need retraining.

## Configuration (Kconfig)

Defaults come from [`Kconfig`](../Kconfig); [`prj.conf`](../prj.conf), then
`boards/<board>.conf`, then `secrets.conf` override them. To change a LAN-specific value
such as the static IP or the broker address, setting it in your `secrets.conf` is enough.

| Option | Default | Meaning |
|--------|---------|---------|
| `SIM_SENSORS`, `SIM_SCADA`, `SIM_ROBOTICS`, `SIM_PUMPS` | off (sensors on in `prj.conf`) | enable a simulation |
| `SIM_BEARING_AI` | off; on in the `stm32` board file | embedded-AI bearing simulation; Cortex-M (or `native_sim` for host tests); needs `scripts/setup-tflm.sh` |
| `SIM_BEARING_AI_DWELL_S` | 15 | seconds the scripted machine stays in each health condition |
| `SIM_WEBSERVER` | off; on for both boards | device-hosted UI + WebSocket (needs `SIM_WIFI`) |
| `SIM_WEBSERVER_PORT` | 80 | HTTP port |
| `SIM_WS_MAX_CLIENTS` | 3 (4 in `prj.conf`) | simultaneous WebSocket viewers |
| `SIM_WS_QUEUE_LEN` | 16 | WebSocket outgoing sample queue |
| `SIM_DEFAULT_PERIOD_MS` | 100 | default period (a sim can override `period_ms()`) |
| `SIM_MAX_TASKS` | 8 | simulation thread slots |
| `SIM_TASK_STACK_SIZE` | 2048 (6144 on `stm32`) | stack per simulation thread |
| `SIM_STATS_PERIOD_S` | 10 | log and publish real-time stats every N seconds (0 = off) |
| `SIM_MQTT` | off; on for both boards | MQTT telemetry, see [mqtt.md](mqtt.md) |
| `SIM_MQTT_BROKER`, `SIM_MQTT_PORT` | 192.168.1.147, 1883 | broker address (IPv4) and port |
| `SIM_MQTT_USER`, `SIM_MQTT_PASSWORD` | empty (anonymous) | set in `secrets.conf` |
| `SIM_MQTT_KEEPALIVE_S`, `SIM_MQTT_QUEUE_LEN` | 30, 16 | keepalive (s), outgoing sample queue |
| `SIM_DEVICE_ID` | `dev-01`; set per board | device segment in topics and MQTT client id |
| `SIM_WIFI`, `SIM_WIFI_SSID`, `SIM_WIFI_PSK` | off | join a network at boot (empty PSK = open) |
| `SIM_STATIC_IPV4` | empty; set per board | static address. Empty means no static address is set; the board files also set `NET_DHCPV4=n`, and DHCP has not been verified |
| `SIM_GATEWAY_IPV4`, `SIM_NETMASK_IPV4` | 192.168.1.1, 255.255.255.0 | used with a static address |

## Adding a simulation

1. Implement `sim::Simulation` ([`core/simulation.h`](../core/simulation.h)) in
   `sims/<name>/<name>.cpp`.
2. Expose a `Simulation &<name>()` factory.
3. Add a `CONFIG_SIM_<NAME>` option in `Kconfig`.
4. Register it in `core/registry.cpp` and `sims/CMakeLists.txt`.

Publish measurements with `net::telemetry::publish(sim, signal, sample)`; the MQTT and
web sinks pick them up with no further changes. Names are limited to 15 characters for the
simulation and 23 for the signal.

## Server side (optional)

The boards work without a server. For MQTT you need a broker reachable at
`SIM_MQTT_BROKER`; the broker used during development is Mosquitto in Docker with
authentication. For the optional browser-to-broker source, add a
[WebSocket listener](web.md#mosquitto-websocket-listener-only-for-the-optional-broker-source).
The broker setup itself is not part of this repository.
