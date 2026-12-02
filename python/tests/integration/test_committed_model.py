"""The committed artifacts agree with each other, perform on the held-out replay
windows, and the generated firmware sources are in sync with them."""
import numpy as np
import onnxruntime as ort
import pytest
import torch
from ai_edge_litert.interpreter import Interpreter

import export
import gen_firmware
from artifacts import ART, GEN, int8_probabilities, meta, window_bank
from bearing import data, model


@pytest.fixture(scope="module")
def bank():
    raw, y, lsb = window_bank()
    return raw.astype(np.float32) / lsb, y


@pytest.fixture(scope="module")
def net():
    n = model.Net()
    n.load_state_dict(torch.load(ART / "net.pt"))
    return n.eval()


def float_logits(net, windows_g):
    x = data.normalise(windows_g).astype(np.float32)[:, None, :]
    with torch.no_grad():
        return net(torch.from_numpy(x)).numpy()


def test_window_bank_shape(bank):
    x, y = bank
    assert x.shape == (32, data.WIN)
    assert np.bincount(y).tolist() == [8, 8, 8, 8]
    assert (x.std(-1) > 0).all()


def test_int8_model_accuracy_on_held_out_windows(bank):
    x, y = bank
    p = int8_probabilities(x)
    pred = p.argmax(1)
    assert (pred == y).mean() >= 0.90, f"{(pred == y).sum()}/32 correct"
    assert (pred[y == 0] == 0).all(), "false alarm on a healthy window"
    assert (((1 - p[:, 0]) > 0.5) == (y != 0)).all(), "anomaly detection must be perfect here"


def test_int8_agrees_with_the_float_checkpoint(bank, net):
    x, y = bank
    f = float_logits(net, x).argmax(1)
    assert (int8_probabilities(x).argmax(1) == f).mean() >= 0.90
    assert (f == y).mean() >= 0.90


def test_onnx_export_matches_the_checkpoint(bank, net):
    x, _ = bank
    sess = ort.InferenceSession(str(ART / "bearing_cnn.onnx"), providers=["CPUExecutionProvider"])
    z = data.normalise(x).astype(np.float32)
    got = np.concatenate([sess.run(None, {"window": w[None, None, :]})[0] for w in z])
    np.testing.assert_allclose(got, float_logits(net, x), atol=1e-3)


def test_metadata_describes_the_tflite_file(net):
    m = meta()
    assert m["classes"] == data.CLASSES
    assert (m["window"], m["fs_hz"], m["macs"]) == (data.WIN, data.FS, model.macs())
    assert m["params"] == sum(p.numel() for p in net.parameters())
    path = ART / "bearing_cnn_int8.tflite"
    assert m["tflite_bytes"] == path.stat().st_size
    it = Interpreter(model_path=str(path))
    it.allocate_tensors()
    for details, prefix in ((it.get_input_details()[0], "input"),
                            (it.get_output_details()[0], "logit")):
        scale, zp = details["quantization"]
        assert scale == pytest.approx(m[f"{prefix}_scale"], rel=1e-6)
        assert zp == m[f"{prefix}_zero_point"]


def test_tflite_weights_come_from_the_committed_checkpoint(net):
    """Catches a retrained net.pt committed without re-running export.py."""
    convs, (wf, _) = export.fold_bn(net)
    it = Interpreter(model_path=str(ART / "bearing_cnn_int8.tflite"))
    it.allocate_tensors()
    tensors = {d["name"]: d["index"] for d in it.get_tensor_details()}
    for li, (w, _, _) in enumerate(convs):
        want = export.quant_w_perchannel(w)[0].transpose(0, 2, 1)[:, :, None, :]
        got = it.get_tensor(tensors[f"conv{li}_w"])
        assert np.abs(got.astype(int) - want.astype(int)).max() <= 1, f"conv{li}"
    want = np.round(wf / (np.abs(wf).max() / 127.0)).clip(-127, 127)
    assert np.abs(it.get_tensor(tensors["fc_w"]).astype(int) - want).max() <= 1


def test_generated_model_sources_are_in_sync(tmp_path, monkeypatch):
    """model_data.cc/.h must be exactly what gen_firmware.py writes today from
    python/artifacts. (The window bank needs the dataset to regenerate, so the
    generator gets placeholder windows and only the model files are compared.)"""
    n = 4 * gen_firmware.PER_CLASS
    monkeypatch.setattr(data, "test_set", lambda: (
        np.zeros((n, data.WIN), np.float32), np.repeat(np.arange(4), gen_firmware.PER_CLASS), None))
    monkeypatch.setattr(gen_firmware, "GEN", tmp_path)
    gen_firmware.main()
    for name in ("model_data.cc", "model_data.h"):
        assert (GEN / name).read_text() == (tmp_path / name).read_text(), \
            f"{name} is stale: run python/gen_firmware.py"

    # same file layout as the committed bank (everything before the sample data)
    head = lambda p: (p / "window_bank.h").read_text().split("= {\n")[0]  # noqa: E731
    assert head(GEN) == head(tmp_path)
