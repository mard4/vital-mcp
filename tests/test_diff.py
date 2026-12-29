import json

import pytest

from vital_mcp import preset as V
from vital_mcp import wavetable as W


@pytest.fixture
def pair(monkeypatch):
    monkeypatch.setattr(V, "vital_config", lambda: {})
    a = V.init_preset()
    return a, V.clone(a)


def test_round_trip(pair, tmp_path):
    a, b = pair
    assert V.diff(a, b) == []
    path = V.save(a, tmp_path / "test.vital")
    loaded, _ = V.load(path)
    assert V.diff(a, json.loads(json.dumps(loaded, sort_keys=True))) == []
    component = b["settings"]["wavetables"][0]["groups"][0]["components"][0]
    frame = component["keyframes"][0]
    frame["wave_data"] = "\n" + frame["wave_data"]
    del b["settings"]["osc_1_level"]
    b["settings"]["lfos"][0].pop("powers")
    b["settings"]["lfos"][0].pop("smooth")
    b["settings"]["lfos"][0]["name"] = "Label"
    b["settings"]["wavetables"][0].update(name="Label", author="Other", version="1")
    assert V.diff(a, b) == []
    b["settings"]["osc_1_level"] = 0.25
    assert V.diff(a, b)[0].startswith("osc_1_level:")


@pytest.mark.parametrize("field", ["points", "powers", "smooth", "square"])
def test_lfo(pair, field):
    a, b = pair
    shape = b["settings"]["lfos"][1]
    if field == "square":
        V.set_lfo(b, 2, "square")
    elif field == "smooth":
        shape[field] = True
    else:
        shape[field][1] = 0.25
    before = V.clone(pair)
    changes = V.diff(a, b)
    assert any("LFO 2" in c and ("points" if field == "square" else field) in c for c in changes)
    assert pair == before


def test_wave_data(pair):
    a, b = pair
    for preset, wave in ((a, "square"), (b, "sine")):
        preset["settings"]["wavetables"][0] = W.build("Same", ["saw", wave])
    before = V.clone(pair)
    changes = V.diff(a, b)
    assert len(changes) == 1
    assert "osc 1 wavetable" in changes[0] and "keyframe 2" in changes[0]
    assert "wave_data" in changes[0] and len(changes[0]) < 160
    assert pair == before


def test_component_settings(pair):
    a, b = pair
    component = b["settings"]["wavetables"][0]["groups"][0]["components"][0]
    component["interpolation"] += 1
    component["keyframes"][0]["position"] += 1
    frame = component["keyframes"][0]
    frame["samples"] = [0] * 4096
    a["settings"]["wavetables"][0]["groups"][0]["components"][0]["keyframes"][0]["samples"] = [1] * 4096
    report = "\n".join(V.diff(a, b))
    assert all(field in report for field in ("interpolation", "position", "samples"))
    assert len(report) < 400


@pytest.mark.parametrize("field", ["bypass", "stereo", "bipolar", "power", "amount"])
def test_duplicate_routes(pair, field):
    a, b = pair
    for preset in pair:
        s = preset["settings"]
        for slot in (1, 2):
            s["modulations"][slot - 1] = {"source": "lfo_1", "destination": "filter_1_cutoff"}
            s[f"modulation_{slot}_amount"] = 0.4
    b["settings"].pop("modulation_1_power")
    assert V.diff(a, b) == []
    b["settings"]["modulation_1_" + field] = 0.4001 if field == "amount" else 1
    change, = V.diff(a, b)
    assert "slot 1" in change and "lfo_1" in change and field in change


def test_tolerance(pair):
    a, b = pair
    b["settings"]["lfos"][0]["powers"][0] = 1e-6
    b["settings"]["modulation_1_amount"] = 1
    assert V.diff(a, b) == []
    b["settings"]["lfos"][0]["powers"][0] = 2e-6
    assert len(V.diff(a, b)) == 1


def test_route_replacement(pair):
    a, b = pair
    for preset, source, amount in ((a, "lfo_1", 0.4), (b, "lfo_2", 0.7)):
        V.set_modulations(preset, [{"source": source, "destination": "filter_1_cutoff", "amount": amount}])
    change, = V.diff(a, b)
    assert "lfo_1" in change and "0.4" in change and "lfo_2" in change and "0.7" in change
    empty = V.clone(a)
    V.set_modulations(empty, [], clear_existing=True)
    assert "0.4" in V.diff(a, empty)[0]
    assert "0.7" in V.diff(empty, b)[0]


def test_line_mapping(pair):
    a, b = pair
    for preset in pair:
        V.set_modulations(preset, [{"source": "lfo_1", "destination": "filter_1_cutoff", "amount": 0.4}])
    route = b["settings"]["modulations"][0]
    route["line_mapping"] = V.lfo_shape({"points": [[0, 0], [1, 1]]})
    assert V.diff(a, b) == []
    route["line_mapping"]["powers"][0] = 0.5
    change, = V.diff(a, b)
    assert "slot 1" in change and "line_mapping" in change and "powers" in change


def test_line_source_label(pair):
    a, b = pair
    for preset, name in ((a, "A"), (b, "B")):
        component = preset["settings"]["wavetables"][0]["groups"][0]["components"][0]
        component["type"] = "Line Source"
        component["keyframes"] = [{"position": 0, "line": dict(V.lfo_shape("triangle"), name=name)}]
    assert V.diff(a, b) == []
    component["keyframes"][0]["line"]["smooth"] = True
    assert "smooth" in V.diff(a, b)[0]


def test_equivalent_encoding(pair):
    a, b = pair
    frame = b["settings"]["wavetables"][0]["groups"][0]["components"][0]["keyframes"][0]
    data = frame["wave_data"]
    # The low two bits before the padding are unused for a 2048-float frame.
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    frame["wave_data"] = data[:-2] + alphabet[alphabet.index(data[-2]) + 1] + "="
    assert W.decode(frame["wave_data"]).tobytes() == W.decode(data).tobytes()
    assert V.diff(a, b) == []
