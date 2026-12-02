"""train -> export -> evaluate -> gen_firmware, run for real on a small synthetic
dataset into a temporary directory. No download, nothing in the repo is touched."""
import json

import numpy as np

import evaluate
import export
import gen_firmware
import train
from bearing import data


def test_whole_pipeline_on_synthetic_data(fake_cwru, tmp_path, monkeypatch):
    art, fig, gen = tmp_path / "artifacts", tmp_path / "figures", tmp_path / "gen"
    art.mkdir()
    fig.mkdir()
    monkeypatch.setattr(data, "RAW", fake_cwru)
    monkeypatch.setattr(train, "OUT", art)
    monkeypatch.setattr(train, "EPOCHS", 3)
    monkeypatch.setattr(export, "OUT", art)
    monkeypatch.setattr(evaluate, "ART", art)
    monkeypatch.setattr(evaluate, "FIG", fig)
    monkeypatch.setattr(gen_firmware, "ART", art)
    monkeypatch.setattr(gen_firmware, "GEN", gen)

    train.main()
    export.main()
    evaluate.main()
    gen_firmware.main()

    results = json.loads((art / "results.json").read_text())
    pytorch, onnx, int8 = results[:3]
    assert pytorch["accuracy"] > 0.9, "the synthetic classes are easy to separate"
    assert abs(onnx["accuracy"] - pytorch["accuracy"]) < 0.005
    assert abs(int8["accuracy"] - pytorch["accuracy"]) < 0.05
    assert results[3]["agreement"] > 0.95

    blob = (art / "bearing_cnn_int8.tflite").read_bytes()
    cc = (gen / "model_data.cc").read_text()
    body = cc[cc.index("= {") + 3:cc.rindex("};\n}")]
    assert bytes(int(v, 16) for v in body.replace("\n", "").replace("\t", "").split(",")
                 if v.strip()) == blob
    assert f"kModelLen = {len(blob)};" in (gen / "model_data.h").read_text()
    assert (gen / "window_bank.h").read_text().count("\n{") == 4 * gen_firmware.PER_CLASS
    assert {p.name for p in fig.glob("*.png")} == {
        "confusion_roc.png", "training.png", "windows.png", "score_hist.png"}
    assert np.isfinite(pytorch["macro_f1"])
