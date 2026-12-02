"""Helpers for tests that look at the committed model and generated firmware sources."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
from ai_edge_litert.interpreter import Interpreter

ROOT = Path(__file__).resolve().parents[2]
ART = ROOT / "python" / "artifacts"
GEN = ROOT / "sims" / "bearing_ai" / "gen"


def meta() -> dict:
    return json.loads((ART / "model_meta.json").read_text())


def window_bank() -> tuple[np.ndarray, np.ndarray, float]:
    """(raw int16 windows, labels, LSB per g) parsed from window_bank.h."""
    text = (GEN / "window_bank.h").read_text()

    def const(name):
        return float(re.search(rf"{name} = ([\d.]+)f?;", text).group(1))

    body = text[text.index("= {") + 3:text.rindex("};")]
    w = np.array([[int(v) for v in row.split(",")] for row in re.findall(r"\{([^{}]+)\}", body)])
    assert len(w) == int(const("kBankWindows"))
    labels = np.arange(len(w)) // int(const("kBankPerClass"))
    return w, labels, const("kLsbPerG")


def int8_probabilities(raw_g: np.ndarray) -> np.ndarray:
    """Class probabilities of the committed int8 model on raw windows (in g),
    through the reference TFLite interpreter."""
    from bearing import data

    m = meta()
    it = Interpreter(model_path=str(ART / "bearing_cnn_int8.tflite"))
    it.allocate_tensors()
    i, o = it.get_input_details()[0], it.get_output_details()[0]
    out = []
    for w in data.normalise(raw_g.astype(np.float32)):
        q = np.clip(np.round(w / m["input_scale"]) + m["input_zero_point"], -128, 127)
        it.set_tensor(i["index"], q.astype(np.int8).reshape(1, -1, 1, 1))
        it.invoke()
        z = (it.get_tensor(o["index"])[0].astype(np.float64) - m["logit_zero_point"]) \
            * m["logit_scale"]
        p = np.exp(z - z.max())
        out.append(p / p.sum())
    return np.array(out)
