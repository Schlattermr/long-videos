"""From topic to checked script: what must never reach the paid voice, and facts corrected late that are shown elsewhere."""
import json
import re

import pytest

from longform import channel_stats, humanize, llm, variety, write
from longform.episode import Episode, no_line, spoken

INTRO = [{"say": "Acme lost five billion dollars.", "shot": {}}, {"say": "The owners got paid anyway.", "shot": {}}, {"say": "So who lost it?", "shot": {}},
         {"say": "", "shot": {"items": [{"type": "title", "title": "How Acme Lost $5 Billion"}]}}]


def _outline(**k):
    return {"title": "How Acme Lost $5 Billion", "title_options": [], "structure": "rivalry", "thumbnail": {"text": "GONE FAST", "number": "$5B"},
            "hook": "Acme lost five billion dollars.", "chapters": [{"title": t, "words": n} for t, n in (("Intro", 70), ("One", 600), ("Two", 600))]} | k


@pytest.fixture
def world(tmp_path, monkeypatch):
    """(episode, the prompts asked, the replies by the words a prompt holds: a value, or a function of the prompt)."""
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path / "eps")
    for m in (variety, channel_stats):
        monkeypatch.setattr(m, "STATE", tmp_path)
    monkeypatch.setattr(write, "_scout_photos", lambda *a: "")
    ep, asked = Episode("ep"), []
    ep.save("topic.json", {"topic": "A chain", "angle": ""})
    ep.save("research.json", {"facts": []})

    def beats(text):
        ci, n = re.findall(r"Write chapter (\d+) .*?(\d+) spoken words", text)[-1]
        return {"beats": INTRO if ci == "0" else [{"say": "word " * int(n), "shot": {}}]}
    replies = {"Plan an episode of about": _outline(), "Write chapter": beats}

    def ask(system, user, *a, **k):
        text = llm._text_of(user)
        asked.append(text)
        r = next((v for x, v in replies.items() if x in text), [])
        return json.loads(json.dumps(r(text) if callable(r) else r))
    monkeypatch.setattr(llm, "ask_json", ask)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "I can't help with that request.")
    return ep, asked, replies


# ---------------------------------------------------------------- only words to be said reach the voice

@pytest.mark.parametrize("raw,said", [
    ("[pause] It sold **forty** stores. (f12)", "It sold forty stores."), ("Narrator: It sold\nthe stores [3].", "It sold the stores."),
    (["It sold.", "Twice."], "It sold. Twice."), ({"text": "It sold."}, "It sold."), (None, ""), ("## It sold the #1 brand", "It sold the #1 brand"),
    ('"We told [Acme] no," he said (twice).', '"We told Acme no," he said (twice).'), ("The narrator: a man paid $5.9B.", "The narrator: a man paid $5.9B.")])
def test_only_the_words_to_be_said_are_kept(raw, said):
    assert spoken(raw) == said and spoken(said) == said


def test_a_remark_about_a_line_never_replaces_it():
    for remark in ("null", "None", "(unchanged)", "No change needed.", "Same as before", "N/A"):
        b = {"say": "It sold the stores.", "shot": {}}
        write.reword(b, remark)
        assert b["say"] == "It sold the stores.", remark
        assert humanize.problem("It worked.", remark, [])
    assert not no_line("Nothing came back.") and not no_line("None of it was true.")


def test_a_script_is_cleaned_as_it_is_written(world):
    ep, _, replies = world
    old = replies["Write chapter"]
    replies["Write chapter"] = lambda t: {"beats": [b | {"say": "[softly] " * bool(b["say"]) + b["say"]} for b in old(t)["beats"]]}
    assert not any("[" in b["say"] for c in write.script(ep)["chapters"] for b in c["beats"])


def test_a_refusal_is_never_the_hook(world):
    ep, _, replies = world
    old, long = replies["Write chapter"], "Acme lost five billion dollars " + "and nobody saw it coming " * 3
    replies["Write chapter"] = lambda t: {"beats": [INTRO[0] | {"say": long.strip()}] + INTRO[1:]} if "Write chapter 0" in t else old(t)
    assert write.script(ep)["chapters"][0]["beats"][0]["say"] == long.strip()


@pytest.mark.parametrize("best,hook", [("verdict", "Acme lost it all."), ("1", "The outline's hook."), ({"line": "Acme lost it all."}, "Acme lost it all."),
                                       ("Nobody saw Acme fall.", "Nobody saw Acme fall.")])
def test_the_winning_hook_is_a_line(monkeypatch, best, hook):
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"hooks": [{"style": "verdict", "line": "Acme lost it all."}], "best": best})
    out = {"hook": "The outline's hook."}
    write.choose_hook(out, "")
    assert out["hook"] == hook


def test_a_one_line_answer_loses_its_wrapping():
    assert write._one_line('Here is a better title:\n**"How Acme Lost $5 Billion"**') == "How Acme Lost $5 Billion"
    assert write._one_line("Acme's $5 Billion \"Mistake\"") == "Acme's $5 Billion \"Mistake\""


# ---------------------------------------------------------------- the episode's length

def test_an_outline_of_only_an_intro_is_asked_again_then_stops(world):
    ep, asked, replies = world
    replies["Plan an episode of about"] = _outline(chapters=[{"title": "Intro", "words": 70}])
    with pytest.raises(RuntimeError, match="only 1 chapter"):
        write.script(ep, outline_only=True)
    assert len(asked) == 2 and not ep.has("script.json")


def test_an_outline_without_its_intro_keeps_its_first_story(world):
    ep, _, replies = world
    replies["Plan an episode of about"] = _outline(chapters=[{"title": t, "words": 400} for t in ("One", "Two", "Three")])
    chs = write.script(ep, outline_only=True)["chapters"]
    assert [c["title"] for c in chs] == ["Intro", "One", "Two", "Three"] and chs[1]["words"] > write.INTRO_WORDS


def test_a_plan_a_little_short_is_brought_up_to_length():
    chs = [{"words": 60}, {"words": 580}, {"words": 580}]
    write.share_words(chs, 1336)
    assert abs(sum(c["words"] for c in chs) - 1336) <= 2


def test_a_chapter_far_over_its_length_is_written_again(world):
    ep, asked, replies = world
    old = replies["Write chapter"]
    replies["Write chapter"] = lambda t: {"beats": [{"say": "word " * 3000, "shot": {}}]} if "Write chapter 1" in t and "Your draft" not in t else old(t)
    out = write.script(ep)
    assert sum("Your draft ran to 3000" in a for a in asked) == 1
    assert len(out["chapters"][1]["beats"][0]["say"].split()) < 1500


# ---------------------------------------------------------------- the fact-check

def _checked(ep, monkeypatch, *replies, **script):
    beats = [{"id": "card", "say": "", "shot": {"items": [{"type": "chapter", "number": 1, "title": "The $9 Billion Year"}]}},
             {"id": "b1", "say": "It lost nine billion dollars.", "shot": {"items": [{"type": "note", "text": "nine"}]}}]
    ep.save("script.json", {"title": "How Acme Lost $9 Billion", "chapters": [{"title": "Intro", "beats": json.loads(json.dumps(INTRO))},
                                                                              {"title": "The $9 Billion Year", "beats": beats}]} | script)
    left, asked = list(replies), []
    monkeypatch.setattr(llm, "ask_json", lambda s, u, **k: (asked.append(u), left.pop(0))[1])
    write.factcheck(ep)
    return ep.load("script.json"), asked


def test_a_reply_that_is_no_factcheck_never_passes_the_script(world, monkeypatch):
    ep = world[0]
    sc, asked = _checked(ep, monkeypatch, {}, {"issues": []})
    assert len(asked) == 2
    (ep.dir / "factcheck.json").unlink()
    with pytest.raises(RuntimeError, match="fact-check"):
        _checked(ep, monkeypatch, {}, {"error": "x"})
    assert not ep.has("factcheck.json")


def test_every_correction_of_a_beat_is_applied(world, monkeypatch):
    sc, _ = _checked(world[0], monkeypatch, {"issues": [{"id": "b1", "say": "It lost five billion dollars."}, {"id": "b1", "say": None, "shot": {"items": [{"type": "note", "text": "five"}]}}]})
    b = sc["chapters"][1]["beats"][1]
    assert b["say"] == "It lost five billion dollars." and b["shot"]["items"][0]["text"] == "five"


def test_corrections_listed_by_beat_are_applied(world, monkeypatch):
    sc, _ = _checked(world[0], monkeypatch, {"issues": {"b1": {"say": "It lost five billion dollars."}, "card": {"shot": {"items": [
        {"type": "chapter", "number": 1, "title": "The $5 Billion Year"}]}}}})
    assert sc["chapters"][1]["beats"][1]["say"] == "It lost five billion dollars."
    assert sc["chapters"][1]["title"] == "The $5 Billion Year"   # the description's chapter list says what the card says


def test_a_corrected_figure_is_corrected_in_the_title_thumbnail_device_and_description(world, monkeypatch):
    extra = {"thumbnail": {"number": "$9B", "text": "OWNERS PAID"}, "packaging": {"titles": ["How Acme Lost $9 Billion", "x"], "thumbnails": [{"number": "$9B"}, {"number": "$2B"}]},
             "description_hook": "Acme lost nine billion dollars in one year.", "device": {"kind": "counter", "label": "LOST", "stops": [{"chapter": 1, "level": 1, "text": "$9B"}]}}
    intro = json.loads(json.dumps(INTRO))
    intro[-1]["shot"]["items"][0]["title"] = "How Acme Lost $9 Billion"
    sc, asked = _checked(world[0], monkeypatch, {"issues": [], "packaging": {
        "title": "How Acme Lost $5 Billion", "thumbnail": {"number": "$5B", "text": "ACME LOST"}, "description_hook": "Acme lost five billion dollars in one year.",
        "device": {"stops": [{"chapter": 1, "text": "$5B"}, {"chapter": 7, "text": "x"}]}, "chapter_titles": [{"chapter": 1, "title": "The $5 Billion Year"}]}},
        **extra, chapters=[{"title": "Intro", "beats": intro}, {"title": "The $9 Billion Year", "beats": [
            {"id": "card", "say": "", "shot": {"items": [{"type": "chapter", "title": "The $9 Billion Year"}]}}]}])
    assert '"$9B"' in asked[0] and "nine billion dollars in one year" in asked[0]
    assert sc["title"] == sc["packaging"]["titles"][0] == sc["chapters"][0]["beats"][-1]["shot"]["items"][0]["title"] == "How Acme Lost $5 Billion"
    assert sc["thumbnail"] == {"number": "$5B", "text": "OWNERS PAID"}   # (words that repeat the title are no correction)
    assert [t["number"] for t in sc["packaging"]["thumbnails"]] == ["$5B", "$2B"]
    assert sc["description_hook"].startswith("Acme lost five") and sc["device"]["stops"][0]["text"] == "$5B"
    assert sc["chapters"][1]["title"] == sc["chapters"][1]["beats"][0]["shot"]["items"][0]["title"] == "The $5 Billion Year"


@pytest.mark.parametrize("packaging", [None, "none", [], {"title": "Acme's bad year", "thumbnail": {"number": "a lot"}, "description_hook": None, "device": {"stops": 3}, "chapter_titles": "x"},
                                       {"title": ["x"], "thumbnail": "x", "device": [], "chapter_titles": [{"chapter": 0, "title": "x"}, {"chapter": 99, "title": "y"}]}])
def test_an_odd_packaging_correction_changes_nothing(world, monkeypatch, packaging):
    th = {"number": "$9B", "text": "OWNERS PAID"}
    sc, _ = _checked(world[0], monkeypatch, {"issues": [], "packaging": packaging}, thumbnail=th)
    assert sc["title"] == "How Acme Lost $9 Billion" and sc["thumbnail"] == th and [c["title"] for c in sc["chapters"]] == ["Intro", "The $9 Billion Year"]


# ---------------------------------------------------------------- the history, and reaching Claude

def test_an_odd_structure_does_not_stop_the_next_episode(world, tmp_path):
    ep, _, replies = world
    replies["Plan an episode of about"] = _outline(structure=["x"], device={"kind": "counter", "stops": 5})
    assert write.script(ep, outline_only=True)["structure"] == ""
    (tmp_path / "episodes.json").write_text(json.dumps([{"slug": "a", "title": "A", "structure": ["x"]}, {"slug": "b", "title": "B", "structure": "rivalry"}]))
    assert "rivalry" not in write._structures_allowed()


def test_an_eight_minute_episode_counts_as_one_of_ours(tmp_path, monkeypatch):
    monkeypatch.setattr(channel_stats, "STATE", tmp_path)
    (tmp_path / "channel-stats.json").write_text(json.dumps({"videos": [{"id": "a", "title": "The episode", "views": 9, "seconds": 471},
                                                                       {"id": "b", "title": "A short", "views": 9, "seconds": 170}]}))
    assert "The episode" in channel_stats.brief() and "A short" not in channel_stats.brief()


@pytest.mark.parametrize("why,tries", [("API Error: 529 Overloaded", 2), ("You've hit your 5-hour limit", 1), ("Command timed out after 1200 seconds", 1)])
def test_a_passing_failure_without_an_api_key_is_tried_once_more(monkeypatch, why, tries):
    calls, waits = [], []

    def fail(*a):
        calls.append(1)
        raise RuntimeError(why)
    monkeypatch.setattr(llm, "_backends", lambda: [("Claude Code", fail)])
    monkeypatch.setattr(llm, "_cc_failures", 0)
    monkeypatch.setattr(llm.time, "sleep", waits.append)
    with pytest.raises(RuntimeError):
        llm.ask("s", "u")
    assert len(calls) == tries and len(waits) == tries - 1


def test_the_format_asked_for_goes_with_a_rewrite_as_json(monkeypatch):
    asked = []
    replies = iter(["Prose.", '{"beats": [1]}'])
    monkeypatch.setattr(llm, "ask", lambda s, u, *a: (asked.append(llm._text_of(u)), next(replies))[1])
    llm.ask_json("s", llm.cached('Reply with JSON: {"beats":[]}', "The previous chapter ended with: " + "x" * 5000))
    assert 'Reply with JSON: {"beats":[]}' in asked[1]
