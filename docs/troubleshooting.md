# Troubleshooting

Related: [building](building.md) · [STM32 Wi-Fi setup](stm32-wifi.md) · [web UI](web.md)

| Symptom | Cause |
|---------|-------|
| `joining` fails / no connection | `secrets.conf` still has `CHANGE_ME`, or the SSID is not on 2.4 GHz |
| Log says `joining ''` | the build had no `secrets.conf` (it is gitignored, so a fresh clone or worktree does not have it) |
| `Did not receive ST67 init over signal` | NCP lacks the T02 firmware, see [stm32-wifi.md](stm32-wifi.md) |
| `st67w611m1_spi: Failed to process SPI: -77` | NCP lacks T02 firmware; flash it, see [stm32-wifi.md](stm32-wifi.md) |
| `no Wi-Fi interface` | shield driver did not start (same as above) or `SHIELD` not set; use `scripts/build.sh` |
| `CONNACK refused: 5` / broker log `not authorised` | wrong `SIM_MQTT_USER/PASSWORD` in `secrets.conf` (check it is not placeholder text) |
| Mosquitto container restarts, `Unable to open pwfile` | `passwd` must be owned by uid 1883: `sudo chown 1883:1883 ~/stack/mosquitto/config/passwd` |
| ESP32 build: `region dram0_0_seg overflowed` | embedded web files must be `static const` in `net/ws/service.c` (non-const copies them into RAM); inspect with `ninja -C build/esp32 ram_report` |
| `connection lost (-11)` every ~15 s | `mqtt_live()` returns `-EAGAIN` when no ping is due; it is not an error (fixed in `net/mqtt/client.cpp`) |
| ESP32 intermittently unreachable (`No route to host`) | Wi-Fi modem sleep drops ARP/TCP; `ESP32_WIFI_STA_POWER_SAVE_NONE=y` is set in the board conf |
| ESP32 unreachable right after flashing | may need one press of EN (cause not found) |
| Browser: Broker chip stays red | Mosquitto has no WebSocket listener on 9001, see [web.md](web.md#mosquitto-websocket-listener-only-for-the-optional-broker-source); the Device chip is independent |
| UI is the tiny fallback page | `web/dist` was not built when the firmware was built: run `scripts/web-build.sh`, then rebuild |
| Web UI hangs or loads only sometimes (ping works, curl works) | browsers hold parallel keep-alive connections plus the WebSocket; `HTTP_SERVER_MAX_CLIENTS=6` and a 3 s inactivity timeout are set in `prj.conf` to avoid running out of slots |
| UI loads from a second device/tab but shows no data (Device chip red or flapping) | Zephyr allows only 1 WebSocket by default (`WEBSOCKET_MAX_CONTEXTS`); set to 8 in `prj.conf`, up to 4 viewers (`SIM_WS_MAX_CLIENTS`), the newest evicts the oldest |
| STM32 build fails on TensorFlow Lite Micro | run `scripts/setup-tflm.sh` once; for version mismatches see [embedded-ai.md](embedded-ai.md#getting-tflm-into-the-build-the-painful-part) |
