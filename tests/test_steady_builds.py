"""A picture built over several lines never changes what is already up: the Delta episode's flow lost and swapped cards
(the visual repair rewrote one beat in the middle of the build), its circled card snapped back at a cut, and a figure
added to a card already up appeared at the cut instead of counting up when said."""
import json

from longform import segments, visual_check
from longform.episode import Episode


def _ep(tmp_path, shots):
    ep = Episode.__new__(Episode)
    ep.dir, ep.slug = tmp_path, "t"
    timing, beats, t0 = {}, [], 0.0
    for k, shot in enumerate(shots):
        bid = f"b{k}"
        timing[bid] = {"seconds": 5.0, "words": []}
        beats.append((bid, {"say": "line", "shot": shot}, {"start": t0, "seconds": 5.0, "chapter": 1}))
        t0 += 5.0
    (tmp_path / "audio").mkdir()
    (tmp_path / "audio" / "timing.json").write_text(json.dumps(timing))
    (tmp_path / "script.json").write_text(json.dumps({"title": "T", "chapters": [{"beats": [b for _, b, _ in beats]}]}))
    ep.load = lambda name: json.loads((tmp_path / name).read_text())
    ep.has = lambda name: (tmp_path / name).exists()
    return ep, {"beats": beats, "start": 0.0, "frames": round(t0 * 30)}


FLOW1 = {"kind": "flow", "title": "Where the fuel goes", "nodes": [{"id": "plant", "label": "Monroe refinery"},
                                                                     {"id": "bill", "label": "Delta's fuel bill"}],
         "links": [{"from": "plant", "to": "bill"}], "highlight": "bill"}


def test_a_circled_card_stays_circled_and_a_new_figure_counts_up_after_the_cut(tmp_path, monkeypatch):
    monkeypatch.setattr(segments, "_hidden", lambda ep: set())
    flow2 = json.loads(json.dumps(FLOW1))
    flow2["nodes"][1]["value"] = "23 cents off a gallon"
    ep, seg = _ep(tmp_path, [FLOW1, flow2])
    b1, b2 = segments.diagram_data(ep, seg)["beats"]
    assert b2["cut"] and b2["highlight"]["at"] < b2["start"]          # the ring already round it stays drawn
    bill = next(n for n in b2["nodes"] if n["id"] == "bill")
    assert bill["at"] < b2["start"] and bill["value_at"] > b2["start"]   # the card stays; its figure arrives after the cut


def test_a_repair_in_the_middle_of_a_build_keeps_every_card_and_the_title(tmp_path, monkeypatch):
    flow2 = json.loads(json.dumps(FLOW1))
    ep, seg = _ep(tmp_path, [FLOW1, flow2])
    sc = {"title": "T", "chapters": [{"beats": [{"say": "line", "shot": FLOW1}, {"say": "line", "shot": flow2}]}]}
    saved = {}
    ep.load = lambda name: json.loads(json.dumps(sc)) if name == "script.json" else {}
    ep.has = lambda name: False
    ep.save = lambda name, data: saved.setdefault(name, data)
    monkeypatch.setattr(visual_check, "_find", lambda sc, bid: (0, sc["chapters"][0]["beats"][1]))
    monkeypatch.setattr(visual_check, "_in_build", lambda ep, bid: True)
    monkeypatch.setattr(visual_check.shots, "fix_shot", lambda new, *a: (new, []))
    rewrite = {"kind": "flow", "title": "Where the plant's profit goes",
               "nodes": [{"id": "plant", "label": "Plant"}, {"id": "lower", "label": "Lower fuel bill"}],
               "links": [{"from": "plant", "to": "lower", "label": "profit comes back"}], "highlight": "lower"}
    visual_check._apply(ep, "b1", rewrite, {})
    kept = saved["script.json"]["chapters"][0]["beats"][1]["shot"] if saved else flow2
    assert kept["nodes"] == FLOW1["nodes"] and kept["title"] == FLOW1["title"]
    assert all(x["to"] != "lower" for x in kept.get("links", [])) and kept.get("highlight") != "lower"


def test_a_web_card_keeps_the_name_it_was_placed_with():
    shot = {"nodes": [{"id": "ed", "label": "Ed Bastian, CEO"}], "links": [], "center": "ed"}
    segments.same_ids(shot, [{"id": "ed", "label": "Ed Bastian"}])
    assert shot["nodes"][0]["label"] == "Ed Bastian"
