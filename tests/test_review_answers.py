"""The rules agreed after the review: no unwatched video is posted by itself, no episode is posted twice, sums on screen add
up, and the 3D share counts the opening's and the outro's shots."""
import json
import re

import pytest

from longform import cinema, sums, visual_check, zernio_post
from longform.episode import Episode


@pytest.fixture
def ep(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    monkeypatch.setattr(visual_check, "HISTORY", tmp_path / "h.json")
    monkeypatch.delenv("VISUAL_CHECK", raising=False)
    return Episode("e")


# ---- holding the post

BAD = [{"severity": "serious"}]


@pytest.mark.parametrize("report,held", [
    (None, "no result"), ({"checked": 0, "problems": []}, "could not run"), ({"checked": 9, "problems": BAD}, "1 serious"),
    ({"checked": 9, "problems": [], "scan_only": True}, "Claude was not available"),
    ({"checked": 9, "problems": [], "failed": "x"}, "broke off"), ({"checked": 60, "unseen": 40, "problems": []}, "40 of the 100"),
    ({"checked": 95, "unseen": 5, "problems": [{"severity": "minor"}]}, "")])
def test_a_video_nobody_looked_at_is_held(ep, monkeypatch, report, held):
    if report is not None:
        ep.save("final/visual-check.json", report)
    assert held in visual_check.hold(ep) and bool(visual_check.hold(ep)) == bool(held)
    monkeypatch.setenv("VISUAL_CHECK", "0")   # switched off on purpose
    assert visual_check.hold(ep) == ""


def test_an_unreadable_report_holds(ep):
    ep.path("final", "visual-check.json").write_text("{")
    assert visual_check.hold(ep)


def test_a_render_machine_that_never_reported_holds(ep):
    ep.save("script.json", {"chapters": []})
    ep.save("shards.json", [[0], [1], []])
    ep.save("repairs/shard-0.json", {"shard": 0, "shots": {}, "report": {"checked": 9, "problems": []}})
    visual_check.merge(ep)
    assert "broke off" in visual_check.hold(ep)


# ---- posting once

def post(tmp_path, monkeypatch, there):
    if not (tmp_path / "meta.json").exists():
        (tmp_path / "meta.json").write_text(json.dumps({"title": "T", "seconds": 1}))
    (tmp_path / "episode.mp4").write_bytes(b"v")
    for k, v in {"ZERNIO_API_KEY": "k", "EPISODE_DIR": str(tmp_path), "POST_AT": "now"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("POSTED_FILE", raising=False)
    monkeypatch.setattr(zernio_post, "youtube_account", lambda *a: {"id": "a", "displayName": "C"})
    monkeypatch.setattr(zernio_post, "upload", lambda *a: "url")
    monkeypatch.setattr(zernio_post.time, "sleep", lambda s: None)
    asked, sent = [], []

    def call(method, path, key, **kw):
        if method == "GET":
            asked.append(kw["params"]["externalId"])
            return {"data": there(asked[-1], sent), "pagination": {"hasMore": False}}
        sent.append(kw)
        if len(sent) == 1 and there is REUSED:
            raise zernio_post.ZernioError("reused", 422, "idempotency_key_reused")
        return 201, {}, {"id": "new"}
    monkeypatch.setattr(zernio_post, "_call", call)
    assert zernio_post.main() == 0
    return json.loads((tmp_path / "zernio-post.json").read_text())["postId"], asked, sent


def REUSED(external, sent):
    return []


def test_an_episode_zernio_already_has_is_not_posted_again(tmp_path, monkeypatch):
    post_id, _, sent = post(tmp_path, monkeypatch, lambda x, sent: [{"id": "old", "status": "scheduled", "externalId": x}])
    assert post_id == "old" and not sent


def test_a_redo_of_a_posted_episode_is_an_episode_of_its_own(tmp_path, monkeypatch):
    ids = []
    for slug in ("one", "two", "two"):
        d = tmp_path / f"{len(ids)}"
        d.mkdir()
        (d / "meta.json").write_text(json.dumps({"episode": slug, "title": "T", "seconds": 1}))
        ids.append(post(d, monkeypatch, lambda x, sent: [])[1][0])
    assert ids[0] != ids[1] == ids[2]


def test_a_post_that_failed_at_zernio_is_a_new_try(tmp_path, monkeypatch):
    first = []
    post_id, asked, sent = post(tmp_path, monkeypatch, lambda x, sent: [] if first and x != first[0] else
                                (first.append(x), [{"id": "old", "status": "failed", "externalId": x}])[1])
    assert post_id == "new" and len(set(asked)) == 2 and sent[0]["json"]["externalId"] == asked[-1]


def test_a_key_used_today_for_another_request_does_not_block_the_post(tmp_path, monkeypatch):
    post_id, _, sent = post(tmp_path, monkeypatch, REUSED)
    keys = [s["headers"]["Idempotency-Key"] for s in sent]
    assert post_id == "new" and len(set(keys)) == 2


# ---- sums

def sheet(*rows):
    return {"kind": "sheet", "rows": [dict(zip(("label", "value", "formula"), r)) for r in rows]}


def receipt(items, total, parts=()):
    return {"kind": "split", "heading": "H", "items": [{"text": t, "amount": a} for t, a in items], "total": {"label": "TOTAL", "amount": total},
            "split": {"title": "", "parts": [{"label": f"p{k}", "value": v, "text": t} for k, (v, t) in enumerate(parts)]}}


@pytest.mark.parametrize("shot", [
    sheet(("a", "$150"), ("b", "1.6%"), ("c", "$2.40", "=B1*B2")), sheet(("a", "$9.4B"), ("b", "$6.3B"), ("c", "67%", "=B2/B1")),
    sheet(("percent", "12"), ("percent", "88", "=100-B1")), sheet(("a", "$2M"), ("b", "$3M"), ("c", "$5M", "=SUM(B1:B2)")),
    sheet(("a", "$882.72"), ("b", "$1,153.89"), ("c", "31%", "=(B2-B1)/B1")), sheet(("a", "about 5"), ("b", "$9", "=B1*2")),
    sheet(("a", "$5"), ("b", "$9", "=NPV(B1)")), receipt([("a", "$8.25B"), ("b", "$15.6B")], "$23.9B"),
    receipt([("a", "$65"), ("b", "$35")], "$100", [(65, "65¢"), (11, "11¢"), (24, "24¢")]),
    receipt([("Cereal", "$4.99")], "$150"), receipt([("a", "$1")], "$1", [(33.4, "33.4%"), (33.3, "33.3%"), (33.3, "33.3%")])])
def test_sums_that_add_up_or_cannot_be_judged_are_left_alone(shot):
    assert sums.faults(shot) == []


@pytest.mark.parametrize("shot", [
    sheet(("a", "$150"), ("b", "1.6%"), ("c", "$24", "=B1*B2")), sheet(("a", "$180M"), ("b", "$30M"), ("c", "$140M", "=B1-B2")),
    sheet(("a", "$9.4B"), ("b", "$6.3B"), ("c", "76%", "=B2/B1")), sheet(("a", "$2M"), ("b", "$3M"), ("c", "$5B", "=B1+B2")),
    receipt([("a", "$60"), ("b", "$35")], "$100"), receipt([("a", "$120")], "$100"),
    receipt([("a", "$1")], "$1", [(65, "65¢"), (45, "45¢")]), receipt([("a", "$100")], "$100", [(65, "56¢"), (35, "35¢")]),
    {"kind": "document", "style": "receipt", "lines": [{"text": "a", "amount": "$8B"}, {"text": "b", "amount": "$15B"}], "total": {"amount": "$33B"}}])
def test_sums_that_do_not_add_up_are_found(shot):
    assert sums.faults(shot)


def test_a_graphic_of_an_odd_shape_never_stops_the_episode():
    for amount in ({}, [], None, True, 5, "1/0", {"a": 1}):
        for kind in ("split", "sheet", "document"):
            sums.faults({"kind": kind, "style": "receipt", "items": [{"text": "a", "amount": amount}, amount], "lines": [amount],
                         "rows": [{"label": "a", "value": amount, "formula": amount}, amount], "total": {"amount": amount},
                         "split": {"parts": [{"label": "p", "value": amount, "text": amount}, amount]}})


def test_a_receipt_printed_over_two_lines_of_narration_is_one_receipt():
    a, b = receipt([("a", "$60"), ("x", "$1")], ""), receipt([("b", "$39")], "$100")
    a["total"] = {}
    assert sums.wrong({"chapters": [{"beats": [{"shot": a}, {"shot": b}]}]}) == []


@pytest.mark.parametrize("claude,kind,result", [("right", "sheet", "corrected"), ("wrong", "board", "dropped"), (None, "board", "dropped")])
def test_a_wrong_sum_is_corrected_once_or_dropped(ep, monkeypatch, claude, kind, result):
    good, bad = sheet(("a", "$180M"), ("b", "$30M"), ("c", "$150M", "=B1-B2")), sheet(("a", "$180M"), ("b", "$30M"), ("c", "$140M", "=B1-B2"))
    ep.save("script.json", {"title": "T", "chapters": [{"title": "C", "beats": [{"id": "b1", "say": "They paid far less than that.", "shot": bad}]}]})
    asked = []
    monkeypatch.setattr(sums.llm, "available", lambda: claude is not None)
    monkeypatch.setattr(sums.llm, "ask_json", lambda *a, **k: (asked.append(1), {"shots": [{"id": "b1", "shot": good if claude == "right" else bad}]})[1])
    assert sums.check(ep)[0]["result"] == result and len(asked) == (claude is not None)
    shot = ep.load("script.json")["chapters"][0]["beats"][0]["shot"]
    assert shot["kind"] == kind and not sums.faults(shot)
    if kind == "board":
        assert "They paid" in shot["items"][0]["text"]
    assert sums.check(ep) == []   # a run going on with this script asks nothing more


# ---- the 3D share

def test_the_share_counts_the_opening_and_the_outro(ep, monkeypatch):
    monkeypatch.setattr(cinema, "SHARE", .5)
    ep.save("timeline.json", [{"id": "a", "seconds": 790.0, "frames": 23700}, {"id": "outro", "seconds": 10.0, "frames": 300}])
    avg, got = (cinema.MIN_S + cinema.MAX_S) / 2, []
    monkeypatch.setattr(cinema, "INTRO", True)
    monkeypatch.setattr(cinema, "OUTRO", True)
    monkeypatch.setattr(cinema, "_intro", lambda ep: [{"title": "i", "start": 0.0, "frames": 750}])
    monkeypatch.setattr(cinema, "_outro", lambda ep: None)
    monkeypatch.setattr(cinema, "_plan_story", lambda ep, n, intro: (got.append(n), {"shots": []})[1])
    cinema.plan(ep)
    assert got == [round((400 - 35) / avg)] and got[0] < cinema.target(ep)
    assert cinema.target(ep, 500) == 0   # already over its share: no more
    monkeypatch.setattr(cinema, "SHARE", 0)
    monkeypatch.setattr(cinema, "SHOTS", 4)
    assert cinema.target(ep, 35) == 4   # a plain count is the story's own


# ---- the workflow

def test_the_workflow_keeps_and_reuses_every_paid_take():
    text = open(".github/workflows/make-episode.yml").read()
    assert '[ -d "private/takes/$SLUG" ]' in text and "*.raw.*" in text and "visual_check.hold" in text
    assert not re.search(r"visual_check\.serious", text)
