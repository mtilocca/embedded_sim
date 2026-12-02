"""Dataset manifest, windowing, normalisation and the train/test split by motor load."""
from collections import Counter

import numpy as np
import pytest

from bearing import data
from fetch_cwru import manifest


def test_manifest_covers_every_class_size_and_load():
    rows = manifest()
    assert len(rows) == 40
    assert len({r["file"] for r in rows}) == 40, "a recording id is listed twice"
    assert Counter(r["cls"] for r in rows) == {"normal": 4, "inner": 12, "ball": 12, "outer": 12}
    assert {r["cls"] for r in rows} == set(data.CLASSES)
    groups = {}
    for r in rows:
        groups.setdefault((r["cls"], r["size"]), []).append(r["load_hp"])
    assert all(sorted(v) == [0, 1, 2, 3] for v in groups.values())


def test_loads_are_split_without_overlap():
    assert not set(data.TRAIN_LOADS) & set(data.TEST_LOADS)
    assert set(data.TRAIN_LOADS) | set(data.TEST_LOADS) == {0, 1, 2, 3}


@pytest.mark.parametrize("n,stride,count", [(512, 512, 1), (1023, 512, 1), (1024, 512, 2),
                                            (1024, 256, 3), (5000, 256, 18)])
def test_windows_count_and_content(n, stride, count):
    sig = np.arange(n, dtype=np.float32)
    w = data.windows(sig, stride)
    assert w.shape == (count, data.WIN)
    for i in range(count):
        np.testing.assert_array_equal(w[i], sig[i * stride:i * stride + data.WIN])


def test_normalise_gives_zero_mean_unit_std_per_window():
    x = np.random.default_rng(0).normal(3.0, 0.2, (5, data.WIN)).astype(np.float32)
    z = data.normalise(x)
    np.testing.assert_allclose(z.mean(-1), 0, atol=1e-5)
    np.testing.assert_allclose(z.std(-1), 1, atol=1e-4)


def test_normalise_ignores_sensor_gain_and_offset():
    x = np.random.default_rng(1).standard_normal(data.WIN)
    np.testing.assert_allclose(data.normalise(x * 7.5 + 2.0), data.normalise(x), atol=1e-5)


def test_normalise_of_a_flat_window_is_finite_zero():
    z = data.normalise(np.full((1, data.WIN), 0.25, np.float32))
    assert np.isfinite(z).all()
    np.testing.assert_allclose(z, 0, atol=1e-6)


def test_load_signal_reads_the_drive_end_channel(fake_cwru, monkeypatch):
    monkeypatch.setattr(data, "RAW", fake_cwru)
    sig = data.load_signal(97)
    assert sig.dtype == np.float32 and sig.shape == (36_000,)
    assert sig.std() > 0, "picked the all-zero fan-end channel"


@pytest.mark.parametrize("split,loads,stride", [("train_set", (0, 1, 2), 256),
                                                ("test_set", (3,), 512)])
def test_splits_use_only_their_loads(fake_cwru, monkeypatch, split, loads, stride):
    monkeypatch.setattr(data, "RAW", fake_cwru)
    x, y, files = getattr(data, split)()
    by_id = {r["file"]: r for r in manifest()}
    assert set(files.tolist()) == {f for f, r in by_id.items() if r["load_hp"] in loads}
    assert len(x) == len(y) == len(files) == len(set(files.tolist())) * ((36_000 - 512) // stride + 1)
    for f in set(files.tolist()):
        assert set(y[files == f].tolist()) == {data.CLASSES.index(by_id[f]["cls"])}
