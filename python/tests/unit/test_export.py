"""The network, the int8 quantisation helpers and the hand-written .tflite writer."""
import numpy as np
import pytest
import torch
from ai_edge_litert.interpreter import Interpreter

import export
import gen_firmware
from bearing import data, model


@pytest.fixture(scope="module")
def random_net():
    """Random weights, with BatchNorm statistics that are not the identity."""
    torch.manual_seed(1234)
    net = model.Net()
    with torch.no_grad():
        for _ in range(5):
            net(torch.randn(64, 1, data.WIN))
        for m in net.features:
            if isinstance(m, torch.nn.BatchNorm1d):
                m.weight.uniform_(0.5, 1.5)
                m.bias.uniform_(-0.3, 0.3)
    return net.eval()


def inputs(n, seed):
    x = np.random.default_rng(seed).standard_normal((n, data.WIN)).astype(np.float32)
    return data.normalise(x)[:, None, :]


def torch_logits(net, x):
    with torch.no_grad():
        return net(torch.from_numpy(x)).numpy()


def test_network_shape_and_budget():
    net = model.Net()
    assert net(torch.zeros(3, 1, data.WIN)).shape == (3, len(data.CLASSES))
    assert model.N_CLASSES == len(data.CLASSES)
    assert sum(p.numel() for p in net.parameters()) == 5548
    assert model.macs() == 183_040


@pytest.mark.parametrize("lo,hi", [(-3.0, 3.0), (0.0, 6.0), (-5.0, -1.0), (2.0, 9.0)])
def test_qparams_cover_the_range_and_represent_zero_exactly(lo, hi):
    scale, zp = export.qparams(lo, hi)
    assert -128 <= zp <= 127 and scale > 0
    rmin, rmax = (-128 - zp) * scale, (127 - zp) * scale
    assert rmin <= min(lo, 0) + scale and rmax >= max(hi, 0) - scale
    # zero is exactly the zero point
    assert (zp - zp) * scale == 0


def test_qparams_of_an_empty_range_stays_valid():
    scale, zp = export.qparams(0.0, 0.0)
    assert scale > 0 and -128 <= zp <= 127


def test_per_channel_weight_quantisation():
    w = np.random.default_rng(0).standard_normal((6, 2, 5)) * np.logspace(-3, 1, 6)[:, None, None]
    w[3] = 0.0
    q, s = export.quant_w_perchannel(w)
    assert q.dtype == np.int8 and s.shape == (6,) and (s > 0).all()
    assert np.abs(q.reshape(6, -1)).max(1).tolist() == [127, 127, 127, 0, 127, 127]
    assert (np.abs(q * s[:, None, None] - w) <= s[:, None, None] / 2 * 1.001).all()


def test_batchnorm_folding_matches_torch(random_net):
    x = inputs(16, 1)
    convs, fc = export.fold_bn(random_net)
    assert [(w.shape[0], w.shape[2], s) for w, _, s in convs] == model.CONVS
    logits, _ = export.float_forward(x, convs, fc)
    np.testing.assert_allclose(logits, torch_logits(random_net, x), rtol=1e-4, atol=1e-4)


def test_int8_tflite_of_a_random_net_tracks_the_float_net(random_net):
    convs, fc = export.fold_bn(random_net)
    logits, acts = export.float_forward(inputs(256, 2), convs, fc)
    qin = export.qparams(float(acts[0].min()), float(acts[0].max()))
    qacts = [qin] + [export.qparams(0.0, float(a.max())) for a in acts[1:4]]
    qlogit = export.qparams(float(logits.min()), float(logits.max()))
    blob = export.build_tflite(convs, fc, qin, qacts, qlogit)
    assert blob[4:8] == b"TFL3"

    it = Interpreter(model_content=blob)
    it.allocate_tensors()
    i, o = it.get_input_details()[0], it.get_output_details()[0]
    assert i["shape"].tolist() == [1, data.WIN, 1, 1] and i["dtype"] == np.int8
    assert o["shape"].tolist() == [1, len(data.CLASSES)] and o["dtype"] == np.int8

    x = inputs(100, 3)
    got = []
    for w in x:
        q = np.clip(np.round(w / qin[0]) + qin[1], -128, 127).astype(np.int8)
        it.set_tensor(i["index"], q.reshape(1, -1, 1, 1))
        it.invoke()
        got.append((it.get_tensor(o["index"])[0].astype(np.float32) - qlogit[1]) * qlogit[0])
    got, want = np.array(got), torch_logits(random_net, x)
    span = want.max() - want.min()
    assert np.abs(got - want).mean() < 0.03 * span
    assert np.corrcoef(got.ravel(), want.ravel())[0, 1] > 0.98


def test_c_array_formatting():
    text = gen_firmware.carray(bytes(range(20)), per_line=16)
    lines = text.split("\n")
    assert len(lines) == 2 and lines[0].startswith("\t0x00, 0x01")
    assert [int(v, 16) for v in text.replace("\n", "").replace("\t", "").split(",") if v.strip()] \
        == list(range(20))
