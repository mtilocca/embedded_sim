"""The whole firmware application, built for native_sim, running in real time and
talking to an MQTT broker and a web client over loopback.

Run through scripts/test.sh integration app (it builds the executable and sets
APP_EXE). The configuration is native_sim.conf next to this file.
"""
import gzip
import json
import os
import subprocess
import urllib.request

import numpy as np
import pytest

from artifacts import ROOT, int8_probabilities, window_bank
from peers import Broker, WebSocket, wait_for

MQTT_PORT, HTTP_PORT, DEVICE = 18831, 18080, "e2e-01"
PREFIX = f"embedded_sim/{DEVICE}/"
AI_SIGNALS = {"p_normal", "p_inner", "p_ball", "p_outer", "anomaly_score",
              "predicted_class", "true_class", "infer_us", "vib_rms"}
PROBS = ["p_normal", "p_inner", "p_ball", "p_outer"]


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    exe = os.environ.get("APP_EXE")
    if not exe or not os.access(exe, os.X_OK):
        pytest.fail("APP_EXE does not point to the built app: use scripts/test.sh integration app")
    broker = Broker(MQTT_PORT)
    log = tmp_path_factory.mktemp("app") / "app.log"
    with open(log, "wb") as f:
        proc = subprocess.Popen([exe, "-no-color"], stdout=f, stderr=subprocess.STDOUT)
    try:
        wait_for(lambda: broker.connects or proc.poll() is not None, 15, "the MQTT connection")
        assert proc.poll() is None, log.read_text(errors="replace")
        yield {"broker": broker, "log": log, "proc": proc}
    finally:
        proc.kill()
        proc.wait()
        broker.close()
        print(log.read_text(errors="replace")[-4000:])


def telemetry(broker, sim):
    """{signal: [decoded payload, ...]} of one simulation as seen by the broker."""
    out = {}
    for topic, payload, _ in list(broker.messages):
        if topic.startswith(PREFIX + sim + "/"):
            out.setdefault(topic.rsplit("/", 1)[1], []).append(json.loads(payload))
    return out


def ai_samples(broker):
    """The bearing_ai publications grouped back into one record per inference."""
    by_t = {}
    for signal, payloads in telemetry(broker, "bearing_ai").items():
        for p in payloads:
            by_t.setdefault(p["t"], {})[signal] = p["v"]
    return [s for _, s in sorted(by_t.items()) if set(s) == AI_SIGNALS]


def test_mqtt_session_has_a_retained_last_will(app):
    c = app["broker"].connects[0]
    assert (c["protocol"], c["level"], c["client_id"]) == (b"MQTT", 4, DEVICE)
    assert c["will_topic"] == PREFIX + "status" and c["will_retain"]
    assert json.loads(c["will_payload"])["state"] == "offline"


def test_device_announces_itself_online(app):
    broker = app["broker"]
    wait_for(lambda: broker.messages, 5, "the first publish")
    topic, payload, retain = broker.messages[0]
    assert topic == PREFIX + "status" and retain
    status = json.loads(payload)
    assert status["state"] == "online" and status["board"].startswith("native_sim")


def test_sensor_and_timing_telemetry_reach_the_broker(app):
    broker = app["broker"]
    wait_for(lambda: len(telemetry(broker, "sensors").get("demo_temp", [])) >= 3
             and "bearing_ai_overruns" in telemetry(broker, "rt"), 20, "sensor and rt signals")
    for p in telemetry(broker, "sensors")["demo_temp"]:
        assert p["u"] == "degC" and p["q"] == "good" and 15.0 <= p["v"] <= 25.0
    rt = telemetry(broker, "rt")
    assert {"sensors_jitter_max", "sensors_exec_avg", "bearing_ai_overruns"} <= set(rt)
    assert all(not r for t, _, r in broker.messages if not t.endswith("/status")), \
        "telemetry must not be retained"


def test_predictions_match_ground_truth_and_the_reference_interpreter(app):
    """Every published inference must be the result for one of the replay windows
    of the reported true class: same probabilities as LiteRT computes on the host
    (so the C++ preprocessing and TFLite Micro agree with python/), same RMS."""
    broker = app["broker"]
    wait_for(lambda: {s["true_class"] for s in ai_samples(broker)} == {0, 1, 2, 3}
             and len(ai_samples(broker)) >= 20, 40, "inferences in all four conditions")
    raw, labels, lsb = window_bank()
    ref = int8_probabilities(raw.astype(np.float32) / lsb)
    rms = raw.astype(np.float64).std(axis=1) / lsb

    samples = ai_samples(broker)
    for s in samples:
        truth = int(s["true_class"])
        got = np.array([s[k] for k in PROBS])
        candidates = np.flatnonzero(labels == truth)
        k = candidates[np.argmin(np.abs(rms[candidates] - s["vib_rms"]))]
        assert s["vib_rms"] == pytest.approx(rms[k], rel=1e-4)
        np.testing.assert_allclose(got, ref[k], atol=0.03, err_msg=f"window {k}")
        assert int(s["predicted_class"]) == int(got.argmax())
        assert (s["anomaly_score"] > 0.5) == (truth != 0)
    correct = np.mean([s["predicted_class"] == s["true_class"] for s in samples])
    assert correct >= 0.8, f"accuracy {correct:.2f} over {len(samples)} live inferences"


def test_web_ui_is_served_from_the_firmware(app):
    dist = ROOT / "web" / "dist"
    source = dist if (dist / "index.html").exists() else ROOT / "web" / "fallback"
    for path, name in (("/", "index.html"), ("/app.js", "app.js"), ("/app.css", "app.css")):
        with urllib.request.urlopen(f"http://127.0.0.1:{HTTP_PORT}{path}", timeout=10) as r:
            assert r.status == 200 and r.headers["Content-Encoding"] == "gzip"
            assert gzip.decompress(r.read()) == (source / name).read_bytes()


def test_websocket_streams_the_same_telemetry(app):
    ws = WebSocket(HTTP_PORT)
    try:
        seen = {}
        wanted = {PREFIX + "status", PREFIX + "sensors/demo_temp",
                  PREFIX + "bearing_ai/predicted_class"}
        for _ in range(500):
            frame = json.loads(ws.text())
            seen[frame["topic"]] = frame["p"]
            if wanted <= set(seen):
                break
        assert wanted <= set(seen), sorted(seen)
        assert seen[PREFIX + "status"]["state"] == "online"
        assert seen[PREFIX + "sensors/demo_temp"]["u"] == "degC"
        assert seen[PREFIX + "bearing_ai/predicted_class"]["v"] in (0, 1, 2, 3)
    finally:
        ws.close()


def test_device_reconnects_when_the_broker_drops_it(app):  # keep last: disruptive
    broker = app["broker"]
    sessions = len(broker.connects)
    broker.drop_client()
    wait_for(lambda: len(broker.connects) > sessions, 20, "a new MQTT session")
    count = len(broker.messages)
    wait_for(lambda: len(broker.messages) > count + 3, 10, "telemetry after reconnecting")
    assert app["proc"].poll() is None
    assert broker.errors == []
