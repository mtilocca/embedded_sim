from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest
from scipy.io import savemat

PY = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PY), str(PY / "data"), str(PY / "tests")]


def synthetic_signal(cls: str, n: int, rng: np.random.Generator) -> np.ndarray:
    """A crude stand-in for a CWRU recording: each class has its own signature."""
    t = np.arange(n) / 12_000
    x = 0.05 * rng.standard_normal(n)
    if cls == "inner":
        x += 0.4 * np.sin(2 * np.pi * 3000 * t) * (np.sin(2 * np.pi * 160 * t) > 0.8)
    elif cls == "ball":
        x += 0.2 * np.sin(2 * np.pi * 1200 * t)
    elif cls == "outer":
        x += 0.6 * np.sin(2 * np.pi * 4500 * t) * (np.sin(2 * np.pi * 105 * t) > 0.9)
    else:
        x += 0.1 * np.sin(2 * np.pi * 60 * t)
    return x.astype(np.float32)


@pytest.fixture(scope="session")
def fake_cwru(tmp_path_factory) -> Path:
    """A directory shaped like python/data/raw (one .mat per manifest entry),
    so nothing here ever needs the real 134 MB download."""
    from fetch_cwru import manifest

    raw = tmp_path_factory.mktemp("raw")
    rng = np.random.default_rng(0)
    for row in manifest():
        sig = synthetic_signal(row["cls"], 36_000, rng)
        key = f"X{row['file']:03d}"
        savemat(raw / f"{row['file']}.mat",
                {f"{key}_FE_time": np.zeros((8, 1)), f"{key}_DE_time": sig[:, None]})
    return raw
