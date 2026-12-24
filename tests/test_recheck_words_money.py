"""Faults found rechecking the money and words side before the run: a chapter paid for twice, correct sums called wrong,
a finish stopped by an empty field, a research reply without facts."""
import json
import time

import pytest

from longform import package, sums, voice, write
from longform.episode import Episode
from tests.test_review_voice import ITEM, SAID, answer, eleven, episode


# ---- a chapter is never paid for twice

def test_a_run_killed_while_a_chapter_is_read_finds_its_audio_next_time(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, [["One two three.", "Four five six."]])

    def killed(*a, **k):
        raise KeyboardInterrupt   # the run is stopped with the request on its way
    sent = eleven(monkeypatch, killed)
    with pytest.raises(KeyboardInterrupt):
        voice.voice_episode(ep)
    note = json.loads((ep.dir / "audio" / "take-00.raw.lost.json").read_text())
    assert note["text"] == SAID and time.time() - note["since"] < 60
    times = {"alignment": {"characters": list(SAID), "character_start_times_seconds": [i * .1 for i in range(len(SAID))]}}
    sent = eleven(monkeypatch, lambda *a, **k: answer(SAID), [dict(ITEM, text="[pause] One two  three. Four five six.", alignments=times)])
    voice.voice_episode(ep)   # (found though the history writes the words a little differently)
    assert sent.call_count == 0 and not (ep.dir / "audio" / "take-00.raw.lost.json").exists()


@pytest.mark.parametrize("status", [401, 429])
def test_a_refused_request_leaves_no_note_to_stop_the_next_run(tmp_path, monkeypatch, status):
    ep = episode(tmp_path, monkeypatch, [["One two three.", "Four five six."]])
    no = lambda *a, **k: type("R", (), {"ok": False, "status_code": status, "text": "no", "headers": {}, "json": lambda s: {}})()
    eleven(monkeypatch, no)
    with pytest.raises(voice.TTSFatal):
        voice.voice_episode(ep)
    sent = eleven(monkeypatch, lambda *a, **k: answer(SAID))   # a key that can't read the history
    voice.voice_episode(ep)
    assert sent.call_count == 1


def test_audio_that_turns_up_after_repeated_server_errors_is_found_by_the_next_run(tmp_path, monkeypatch):
    ep = episode(tmp_path, monkeypatch, [["One two three.", "Four five six."]])
    no = type("R", (), {"ok": False, "status_code": 503, "text": "no", "headers": {}, "json": lambda s: {}})()
    eleven(monkeypatch, lambda *a, **k: no, [])
    with pytest.raises(voice.TTSFatal):
        voice.voice_episode(ep)
    times = {"alignment": {"characters": list(SAID), "character_start_times_seconds": [i * .1 for i in range(len(SAID))]}}
    sent = eleven(monkeypatch, lambda *a, **k: answer(SAID), [dict(ITEM, alignments=times)])
    voice.voice_episode(ep)
    assert sent.call_count == 0


@pytest.mark.parametrize("status", [500, 503])
def test_an_error_after_the_audio_was_made_is_not_paid_for_twice(tmp_path, monkeypatch, status):
    ep = episode(tmp_path, monkeypatch, [["One two three.", "Four five six."]])
    no = type("R", (), {"ok": False, "status_code": status, "text": "no", "headers": {}, "json": lambda s: {}})()
    times = {"alignment": {"characters": list(SAID), "character_start_times_seconds": [i * .1 for i in range(len(SAID))]}}
    sent = eleven(monkeypatch, [no, answer(SAID)], [dict(ITEM, alignments=times)])
    voice.voice_episode(ep)
    assert sent.call_count == 1
    for f in (ep.dir / "audio").glob("take-00.raw.*"):
        f.unlink()
    (ep.dir / "audio" / "timing.json").unlink()
    sent = eleven(monkeypatch, [no, answer(SAID)], [])   # not made: sent again
    voice.voice_episode(ep)
    assert sent.call_count == 2


# ---- sums

def sheet(*rows):
    return {"kind": "sheet", "rows": [dict(zip(("label", "value", "formula"), r)) for r in rows]}


REV, COST = ("Sales", "$3.1B"), ("Costs", "$7.4B")


@pytest.mark.parametrize("shot", [
    sheet(REV, COST, ("Loss", "$4.3B", "=B1-B2")),
    sheet(REV, COST, ("Share", "42%", "=B1/B2*100")),
    sheet(("A day", "$600K"), ("A year", "$220M", "=B1*365")),
    {"kind": "split", "items": [{"text": "Room", "amount": "$100"}, {"text": "Tax", "amount": "13%"}], "total": {"amount": "$113"}},
    {"kind": "split", "split": {"parts": [{"label": "a", "value": 3.2, "text": "$3.2B"}, {"label": "b", "value": 5.9, "text": "$5.9B"}]}},
])
def test_right_sums_written_the_usual_way_are_left_alone(shot):
    assert sums.faults(shot) == []


@pytest.mark.parametrize("shot", [
    sheet(REV, COST, ("Profit", "$4.3B", "=B1-B2")),
    sheet(REV, COST, ("Loss", "$6.3B", "=B1-B2")),
    sheet(("A day", "$600K"), ("A year", "$250M", "=B1*365")),
    sheet(("Room", "$100"), ("Tax", "$13"), ("Total", "$110", "=B1+B2")),
])
def test_wrong_sums_are_still_found(shot):
    assert sums.faults(shot)


# ---- odd replies

def test_empty_fields_do_not_stop_the_description(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("x")
    ep.save("script.json", {"title": "T", "description_hook": None, "chapters": [{"title": "A", "beats": [
        {"id": "a", "say": "", "facts": None}, {"id": "b", "say": "hi", "facts": ["f1", {"id": 1}]}]}]})
    ep.save("research.json", {"facts": [{"id": "f1", "source": None, "url": "https://e.org/1"}, {"id": "f2", "url": "https://e.org/2"}, "x"],
                              "series": None, "quotes": None})
    ep.save("timeline.json", [{"id": "a", "chapter": 0, "start": 0, "seconds": 20}])
    text = package.description(ep, "music")
    assert "- Source: https://e.org/1" in text and "e.org/2" not in text


def test_research_without_facts_is_asked_again_and_never_saved(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    good = {"facts": [{"id": "f1", "claim": "c"}]}
    for n, replies in enumerate(([{}, good], [[1, 2], good], [{}, {"facts": None}])):
        ep = Episode(f"e{n}")
        ep.save("topic.json", {"topic": "T"})
        left = list(replies)
        monkeypatch.setattr(write.llm, "ask_json", lambda *a, **k: left.pop(0))
        if good in replies:
            assert write.research(ep) == good
        else:
            with pytest.raises(RuntimeError, match="without facts"):
                write.research(ep)
            assert not ep.has("research.json")


# ---- a render machine that fails

def test_a_failed_render_machine_does_not_stop_the_finish():
    """(its segments are rendered by the finish, and the video is held: test_review_answers.py)"""
    import yaml
    job = yaml.safe_load(open(".github/workflows/make-episode.yml"))["jobs"]["finish"]
    assert job["if"] == "${{ !cancelled() && needs.prepare.outputs.go == 'true' && needs.render.result != 'skipped' }}"


# ---- a visual repair keeps the sums right

def test_a_repair_that_breaks_a_receipts_sum_is_not_used(tmp_path, monkeypatch):
    from longform import visual_check
    receipt = lambda items: {"kind": "split", "heading": "$100 OF SALES", "items": [{"text": t, "amount": a} for t, a in items],
                             "total": {"label": "TOTAL", "amount": "$100"}}
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path, raising=False)
    ep = Episode("e")
    good = [("Fares", "$65"), ("Spent on board", "$35")]
    ep.save("script.json", {"title": "T", "chapters": [{"title": "C", "beats": [
        {"id": "c00b000", "say": "One.", "shot": receipt(good)}, {"id": "c00b001", "say": "Two.", "shot": receipt(good)}]}]})
    before = ep.load("script.json")
    assert not visual_check._apply(ep, "c00b001", receipt([("Your cruise spending", "$100")]), {})   # printed under the two above it
    assert not visual_check._apply(ep, "c00b000", receipt([("Fare", "$60"), ("Spent on board", "$35")]), {})
    assert not visual_check._apply(ep, "c00b001", dict(receipt(good), total={"label": "TOTAL", "amount": "$90"}), {})   # (its lines stay as they are)
    assert ep.load("script.json") == before
    assert visual_check._apply(ep, "c00b001", dict(receipt(good), heading="$100 OF SALES, 2025"), {})


# ---- what the test run's video showed

def test_the_voices_numbers_are_figures_on_a_card():
    from longform.device import figures
    for said, shown in {
        "Bernstein said the cash would last through twenty twenty one.": "Bernstein said the cash would last through 2021.",
        "closes at seven hundred and seventy million dollars a month.": "closes at $770 million a month.",
        "fall sixty point six percent in March": "fall 60.6% in March", "at eleven and a half percent.": "at 11.5%.",
        "In twenty twenty, one company": "In 2020, one company", "about a hundred and ten dollars a barrel": "about $110 a barrel",
        "On November twenty second": "On November twenty second", "the nineteen eighties": "the nineteen eighties",
        "four dollars and fifty six cents": "$4.56", "two to three dollars": "two to three dollars", "one of two ships": "one of two ships",
    }.items():
        assert figures(said) == shown


def test_a_missing_portrait_leaves_a_name_not_just_a_job():
    from longform import segments
    assert segments._no_photo_note({"query": "David Bernstein", "caption": "CFO"}) == "David Bernstein, CFO"
    assert segments._no_photo_note({"query": "Carnival Panorama ship", "caption": "One that stayed"}) == "One that stayed"
    card = segments._enrich_sparse([{"type": "note", "text": "David Bernstein, CFO", "at": 1}], "He said the cash would last through twenty twenty one.", 0)[0]
    assert card["icon"] == "person" and card["sub"].endswith("2021.")


def test_a_webp_photo_is_also_asked_for_under_its_png_thumbnail():
    from longform import photos
    urls = photos._smaller("https://upload.wikimedia.org/wikipedia/commons/thumb/e/ea/A.webp/1280px-A.webp")
    assert urls[1].endswith("/1280px-A.webp.png") and urls[-1] == "https://upload.wikimedia.org/wikipedia/commons/e/ea/A.webp"
    assert not any(u.endswith(".jpg.png") for u in photos._smaller("https://upload.wikimedia.org/wikipedia/commons/thumb/e/ea/A.jpg/1280px-A.jpg"))


def test_a_thumbnail_photo_of_something_else_is_not_used(tmp_path, monkeypatch):
    from longform import llm, package
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "image_block", lambda f: {"type": "text", "text": "x"})
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"pick": 1, "fits": False})
    assert package._best_thumb_photo(["warship.jpg"], {"title": "T"}, {"photo_query": "cruise ship"}, {}) is None
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"pick": 2, "fits": True})
    assert package._best_thumb_photo(["a.jpg", "b.jpg"], {"title": "T"}, {}, {}) == "b.jpg"
