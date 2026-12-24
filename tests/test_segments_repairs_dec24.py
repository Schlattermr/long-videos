"""Segments, the visual check and its repairs: faults found by the review of 24 December."""
import copy

from longform import cinema, segments
from longform import visual_check as vc
from longform.episode import Episode
from test_review_segments_check import PIC, make_ep, needs_ffmpeg, note, shot_of


def web(**extra):
    return {"kind": "web", "title": "Who knew", "nodes": [{"id": "ann", "label": "Ann Lee", "photo": "Ann Lee"}, {"id": "bo", "label": "Bo Ray"}],
            "links": [{"from": "ann", "to": "bo", "label": "hired"}], **extra}


def signatures(ep, monkeypatch, only=None):
    """Each segment's signature, with the renderers and ffmpeg played by the test."""
    def raw(ep, seg, out, *a):
        out.with_suffix(".raw.mp4").write_bytes(b"x")
        return out.with_suffix(".raw.mp4")
    for name in ("render_scene", "render_board", "render_diagram"):
        monkeypatch.setattr(segments, name, raw)
    with monkeypatch.context() as m:
        m.setattr(segments.subprocess, "run", lambda cmd, **k: segments.Path(cmd[-1]).write_bytes(b"x"))
        return [f.with_suffix(".sig").read_text() for f in segments.render_all(ep, only=only)]


def test_a_portrait_does_not_tie_a_segment_to_the_machine_that_drew_it(monkeypatch, tmp_path):
    sigs = []
    for k in range(2):
        monkeypatch.setattr("longform.episode.EPISODES", tmp_path / f"machine{k}")
        ep = make_ep("web", [web()])
        ep.path("media", "ann.jpg").write_bytes(b"x")
        ep.save("media/index.json", {"b0:web:ann": {"file": "media/ann.jpg", "query": "Ann Lee"}})
        sigs.append(signatures(ep, monkeypatch))
    assert sigs[0] == sigs[1]


def test_a_scene_partly_under_a_3d_shot_that_never_came_is_not_rendered_again(monkeypatch):
    office = {"kind": "scene", "set": "office"}
    ep = make_ep("partly", [office, dict(office, set="bar"), note("a"), note("b")])
    ep.save("cinema/plan.json", {"shots": [{"id": "s1", "beats": ["b1", "b2"], "start": 2.0, "frames": 120}]})
    monkeypatch.setattr(cinema, "ASSUME_PLANNED", True)
    machine = signatures(ep, monkeypatch)
    monkeypatch.setattr(cinema, "ASSUME_PLANNED", False)
    finish = signatures(ep, monkeypatch)
    assert machine[0] == finish[0]    # the scene was drawn whole
    assert machine[1] != finish[1]    # the board's beat was left empty


def test_a_portraits_credit_keeps_its_licence():
    ep = make_ep("credit", [web()])
    credit = '"' + "A long title " * 6 + '" by Some Photographer, CC BY-SA 4.0'
    ep.save("media/index.json", {"b0:web:ann": {"file": "media/ann.jpg", "query": "Ann Lee", "credit": credit, "needs_credit": True}})
    ann = segments.diagram_data(ep, segments.plan_segments(ep)[0])["beats"][0]["nodes"][0]
    assert ann["credit"].endswith("by Some Photographer, CC BY-SA 4.0") and len(ann["credit"]) <= 90


def test_the_check_reads_a_frame_and_a_severity_written_another_way(monkeypatch):
    fr = {"id": "b0", "file": PIC, "time": 1.0, "say": "", "meant": ""}
    monkeypatch.setattr(vc.llm, "ask_json", lambda *a, **k: {"problems": [{"frame": "Frame 2", "severity": "Serious", "what": "black"},
                                                                          {"frame": None, "severity": "serious", "what": "?"}]})
    (p,) = vc._judge([dict(fr, id="b9"), fr])
    assert (p["id"], p["severity"]) == ("b0", "serious")


def test_a_repair_in_a_built_sheet_receipt_or_page_keeps_what_is_already_up():
    sheet = {"kind": "sheet", "title": "One store", "rows": [{"label": "Sales", "value": "$100"}, {"label": "Rent", "value": "$30"}]}
    more = dict(sheet, rows=sheet["rows"] + [{"label": "Left over", "value": "$70"}])
    split = {"kind": "split", "heading": "$100 OF SALES", "items": [{"text": "Fares", "amount": "$65"}, {"text": "On board", "amount": "$35"}],
             "total": {"label": "TOTAL", "amount": "$100"}}
    page = {"kind": "document", "style": "memo", "heading": "The lease", "lines": [{"text": "Rent is due monthly"}, {"text": "No refunds"}]}
    for name, a, b, key, word in (("sheet", sheet, more, "rows", "label"), ("split", split, split, "items", "text"), ("page", page, page, "lines", "text")):
        ep = make_ep("built-" + name, [a, b])
        rewrite = copy.deepcopy(a)
        rewrite[key][0][word] = "Short"
        rewrite["heading"] = "Another"
        vc._apply(ep, "b0", rewrite, {})
        now = shot_of(ep, 0)
        assert now[key] == a[key] and (name != "page" or now["heading"] == a["heading"])


def test_a_repair_in_a_built_web_keeps_its_portraits():
    ep = make_ep("portrait", [web(), web()])
    media = {"b0:web:ann": {"file": "media/ann.jpg", "query": "Ann Lee"}}
    ep.save("media/index.json", media)
    rewrite = web(links=[])
    rewrite["nodes"][0].pop("photo")
    assert vc._apply(ep, "b0", rewrite, vc._photo_pool(ep, "b0", shot_of(ep, 0)))
    assert ep.load("media/index.json") == media and shot_of(ep, 0)["nodes"] == web()["nodes"]


def test_a_photo_without_a_picture_keeps_the_persons_name_in_a_repaired_board():
    ep = make_ep("name", [note("a")])
    new, _ = vc._photos_follow(ep, "b0", {"items": [{"type": "photo", "query": "Ann Lee", "caption": "CFO"}]}, {})
    assert new["items"] == [{"type": "note", "text": "Ann Lee, CFO"}]


def test_the_rewind_screen_is_as_long_at_the_start_of_a_segment_as_inside_one():
    ep = make_ep("rewind", [note("a"), note("b")], frames=83)
    seg = segments.plan_segments(ep)[0]
    for k, (bid, beat, t) in enumerate(seg["beats"]):
        only = dict(seg, beats=[(bid, dict(beat, edit={"transition": "rewind"}), t)])
        a, b = (float(x) for x in segments.rewind_filter(only).split("between(t,")[1].split(")")[0].split(","))
        assert len([f for f in range(166) if a <= f / 30 <= b]) == round(segments.REWIND * 30), k


def test_the_check_never_looks_while_a_ring_is_half_drawn():
    flow = {"kind": "flow", "title": "Money", "nodes": [{"id": "a", "label": "Banks"}, {"id": "b", "label": "Acme"}],
            "links": [{"from": "a", "to": "b", "at": .9}], "highlight": "b"}
    ep = make_ep("ring", [flow, note("x")], frames=150)
    seg = segments.plan_segments(ep)[0]
    ring = segments.diagram_data(ep, seg)["beats"][0]["highlight"]["at"]
    at = vc._check_time(0.0, 5.0, vc._deliberate(ep))
    assert 1.5 <= at < ring or at > ring + .6


@needs_ffmpeg
def test_the_rewinds_tracking_bars_roll_across_the_whole_picture():
    import subprocess

    import numpy as np
    ep = make_ep("bars", [note("a")], frames=90)
    seg = segments.plan_segments(ep)[0]
    seg["beats"][0][1]["edit"] = {"transition": "rewind"}
    still = segments.rewind_filter(seg).replace("noise=alls=55", "noise=alls=0")
    r = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=gray:s=1920x1080:r=30", "-frames:v", "8", "-vf", still[1:] + ",format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, check=True)
    x = np.frombuffer(r.stdout, np.uint8).reshape(-1, 1080, 1920).astype(int)
    tops = [int(np.argmax(np.diff(f[:, 30]) > 60)) for f in x]   # the thin bright bar
    assert len(set(tops)) == len(tops)
    assert abs(x[:, :, 30] - x[:, :, 1880]).max() < 12
