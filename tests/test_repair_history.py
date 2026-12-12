import json
from unittest import mock

from longform import visual_check as vc
from longform.episode import Episode


def _report(kinds, repaired=()):
    first = [{"id": f"b{k}", "time": k, "at": f"0:0{k}", "severity": "minor", "what": f"{kind} here",
              "say": "", "file": "", "kind": kind, "scene": scene} for k, (scene, kind) in enumerate(kinds)]
    return {"checked": 10, "problems": [], "first": first,
            "repairs": [{"id": f"b{k}", "result": "fixed (rewritten)"} for k in repaired]}


def test_findings_are_kept_per_episode_and_recurring_ones_listed(tmp_path, monkeypatch):
    monkeypatch.setattr(vc, "HISTORY", tmp_path / "repair_history.json")
    monkeypatch.setenv("EPISODES_DIR", str(tmp_path / "eps"))
    vc.remember(Episode("ep-one"), _report([("chart", "labels_collide"), ("board", "wrong_photo")], repaired=[0]))
    vc.remember(Episode("ep-two"), _report([("chart", "labels_collide"), ("board", "wrong_photo"), ("timeline", "cut_off")]))
    vc.remember(Episode("ep-two"), _report([("chart", "labels_collide"), ("board", "wrong_photo")]))   # a re-run replaces its own
    vc.remember(Episode("ep-three"), _report([("board", "wrong_photo")]))
    hist = json.loads((tmp_path / "repair_history.json").read_text())
    assert sum(h["episode"] == "ep-two" for h in hist) == 2
    assert hist[0]["result"].startswith("fixed") and hist[1]["result"] == "not repaired"
    text = vc.recurring(latest="ep-three")
    assert "chart: labels, values or notes on top of each other" in text and "not seen this run" in text
    assert "1 repaired by Claude" in text
    assert "board: a photo that doesn't show" in text and "content, not code" in text
    assert "timeline" not in text   # once only


def test_an_episode_with_nothing_found_still_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(vc, "HISTORY", tmp_path / "h.json")
    vc.remember(Episode("a"), _report([("flow", "overlap")]))
    vc.remember(Episode("b"), {"checked": 5, "problems": [], "first": []})
    assert vc.recurring(latest="b").startswith("**Recurring repairs:** nothing found")


def test_the_judge_labels_each_finding(tmp_path):
    frame = {"id": "b1", "time": 1.0, "say": "x", "meant": "y", "file": tmp_path / "f.jpg", "scene": "chart"}
    ans = {"problems": [{"frame": 1, "severity": "minor", "kind": "labels_collide", "what": "a"},
                        {"frame": 1, "severity": "minor", "kind": "made_up", "what": "b"}]}
    with mock.patch.object(vc.llm, "ask_json", return_value=ans), mock.patch.object(vc.llm, "image_block", return_value={}):
        out = vc._judge([frame])
    assert [(p["kind"], p["scene"]) for p in out] == [("labels_collide", "chart"), ("other", "chart")]
