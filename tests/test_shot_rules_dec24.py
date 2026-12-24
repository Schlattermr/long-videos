"""The rules that turn the written shots into ones the renderers draw: the same answer every time, and nothing false."""
import copy
import importlib
import json

import pytest

from longform import episode, shots, variety
from longform.episode import Episode

CAST = {"ann": {"name": "Ann Lee", "look": {}}, "bob": {"name": "Bob Ray", "look": {}}}
TITLES = {"episode": "T", "chapters": ["a", "b"]}


def _fix(shot):
    return shots.fix_shot(copy.deepcopy(shot), CAST, TITLES, 1)[0]


def _lint(tmp_path, monkeypatch, script):
    monkeypatch.setattr(episode, "EPISODES", tmp_path)
    ep = Episode("e")
    ep.save("script.json", script)
    shots.lint(ep)
    first = ep.load("script.json")
    shots.lint(ep)
    return first, ep.load("script.json")


@pytest.mark.parametrize("place,mark", [("courtroom", "table_l"), ("courtroom", "back_right"), ("interrogation", "left")])
def test_someone_told_to_sit_is_never_put_in_the_judges_or_a_suspects_chair(place, mark):
    a = _fix({"kind": "scene", "set": place, "cast": [{"id": "ann", "mark": mark, "pose": "sit_slump"}]})["cast"][0]
    assert a["mark"] == mark   # (the renderer brings a chair)
    b = _fix({"kind": "scene", "set": "courtroom", "cast": [{"id": "ann", "mark": "judge", "pose": "sit"}]})["cast"][0]
    assert b["mark"] == "judge"   # asked for


def test_someone_seated_after_a_walk_that_goes_nowhere_does_not_move_at_the_next_check():
    shot = {"kind": "scene", "set": "office", "cast": [{"id": "ann", "mark": "left", "pose": "sit", "walk": {"to": "left"}}]}
    once = _fix(shot)
    assert once["cast"][0]["mark"] == "desk" and _fix(once) == once


def test_a_scene_written_with_a_capital_gives_the_episode_its_way_in_at_once(tmp_path, monkeypatch):
    say = " ".join(["word"] * 30)
    beats = [{"id": "x", "say": "hook", "shot": {"kind": "Scene", "set": "office"}},
             {"id": "y", "say": say, "shot": {"kind": "board", "items": [{"type": "note", "text": "n"}]}}]
    one, two = _lint(tmp_path, monkeypatch, {"title": "T", "cast": {}, "chapters": [{"title": "Intro", "beats": beats}]})
    assert [b["id"] for b in one["chapters"][0]["beats"]] == ["intro", "x", "y", "outro"] and one == two


def test_a_strike_with_nothing_before_it_is_not_an_empty_board():
    assert _fix({"kind": "board", "items": [{"type": "strike", "text": "not quite."}]})["items"] == [{"type": "note", "text": "not quite."}]
    assert not _fix({"kind": "board", "items": [{"type": "strike"}]})["items"]
    kept = _fix({"kind": "board", "items": [{"type": "note", "text": "a"}, {"type": "strike", "text": "b"}]})["items"]
    assert [i["type"] for i in kept] == ["note", "strike"]


@pytest.mark.parametrize("word,prop", [("contract", None), ("chair", None), ("oil_barrel", None), ("cash_stack", "cash"), ("newspapers", "newspaper")])
def test_an_object_there_is_no_model_of_is_left_out_not_swapped_for_another(word, prop):
    got = [p["type"] for p in _fix({"kind": "scene", "set": "office", "props": [{"type": word}]})["props"]]
    assert got == ([prop] if prop else [])


@pytest.mark.parametrize("name,place", [("supermarket", "store"), ("courthouse", "courtroom"), ("harbor", "port"), ("private_jet", "jet")])
def test_a_place_by_another_name_is_that_place(name, place):
    assert _fix({"kind": "scene", "set": name})["set"] == place


@pytest.mark.parametrize("text", ["Fees of 5-10% on each sale", "Fees of 5 to 10%", "between 5 and 10% of sales", "20\u201330% of staff", "3 or 4%"])
def test_a_range_is_never_shown_as_its_upper_end(text):
    assert variety._figure_item(text, text) is None


def test_a_figures_label_reads_as_words():
    label = lambda text, head: variety._figure_item(text, head)["label"]
    assert label("Fees of 3% on each sale", "Costs rise") == "Fees of 3% on each sale"
    assert label("SHARES: -6% IN MAY", "Stocks plunge 16%") == "SHARES IN MAY"   # 16% is not 6%
    assert label("$5M LOST", "Acme loses $5M") == "Acme loses $5M"


def test_texts_and_windows_past_their_beats_keep_who_said_what_once():
    th = {"kind": "thread", "messages": [{"from": "Al", "text": "We can't pay"}, {"from": "Bo", "text": "Then stop"}]}
    desk = {"kind": "desktop", "windows": [{"title": "Inbox", "lines": ["Forecast missed"]}]}
    beats = [{"say": "s", "shot": copy.deepcopy(x)} for x in (th, th, th, desk)]
    variety.cap_media(beats)
    a, b = (x["shot"]["items"][0] for x in beats[2:])
    assert a["title"] == "" and [r["text"] for r in a["items"]] == ["Al: We can't pay", "Bo: Then stop"]
    assert b == {"type": "note", "text": "Inbox: Forecast missed"}


def test_a_timeline_card_ends_where_its_words_do():
    assert shots._clip_event("Regulator requires the sale of 120 stores to Harbour Partners") == "Regulator requires the sale of 120 stores to Harbour Partners"
    assert shots._clip_event("Acme announces a 30-day break. Its rivals cheer") == "Acme announces a 30-day break"
    assert shots._clip_event("The loss is $2B. Debt is $9B") == "The loss is $2B"
    assert shots._clip_event("Deal closes; y") == "Deal closes"
    long = shots._clip_event("Acme says that it will sell or close its very old theatre on the corner by next summer")
    assert len(long) <= 70 and long.endswith("…")


@pytest.mark.parametrize("year,era", [(1987, "vhs"), ("the 1950s", "film"), ("July 1969", "film"), ("late 1990s", "vhs"), ("c. 1920", "silent"),
                                      ("2024", ""), (0, ""), (87, ""), (None, ""), ("19th century", "")])
def test_the_era_of_a_year_however_it_is_written(year, era):
    assert variety.era_for_year(year) == era


def test_the_prompt_states_what_the_checks_hold_it_to(monkeypatch):
    from longform import config, write
    for minutes, want in ((8, "around 7-11 in an episode"), (14, "around 12-20 in an episode")):
        monkeypatch.setattr(config, "TARGET_MINUTES", float(minutes))
        assert want in importlib.reload(write).VISUALS
    monkeypatch.undo()
    v = importlib.reload(write).VISUALS
    assert "{" + "round" not in v and "220 characters" in v and "110 characters" in v


RESEARCH = {
    "series": [{"name": "Acme Motors store count (year-end)", "unit": "stores", "points": [["2021", 8], ["2022", 9], ["2023", 7]]},
               {"name": "Acme average fuel price", "unit": "US cents per gallon", "points": [["2021", -11], ["2022", 23], ["2023", 10]]},
               {"name": "Acme operating margin", "unit": "percent of sales", "points": [["2021", 4.7], ["2022", -22], ["2023", 1]]}],
    "timeline": [["2019-03", "Acme opens a plant"], ["2020-03", "Acme opens a second plant"], ["2020-08", "Fire breaks out at the Acme warehouse"],
                 ["2020-11-02", "Acme closes a warehouse"], ["Sept 27, 2022", "Acme is fined"]]}


def _graphic(say):
    return shots.as_graphic({"say": say, "shot": {}}, RESEARCH, set())


def test_a_line_that_only_names_the_company_gets_no_chart_of_its_figures():
    assert _graphic("A driver for Acme Motors stood up. He spoke for one hour, about half of it thanks.") is None
    fuel = _graphic("Its average fuel price hit twenty three cents")
    assert fuel["title"] == "Acme average fuel price (US cents per gallon)" and fuel["prefix"] == fuel["suffix"] == ""
    assert _graphic("The operating margin fell by twenty two percent")["suffix"] == "%"


def test_the_circled_event_is_the_one_the_line_is_about():
    g = _graphic("Then, in August two thousand twenty, a fire broke out.")
    assert g["events"][g["focus"]] == {"date": "Aug 2020", "text": "Fire breaks out at the Acme warehouse"}
    g = _graphic("In twenty twenty Acme had a hard time.")   # any of three: none is circled
    assert g["kind"] == "timeline" and "focus" not in g
    g = _graphic("In September twenty twenty two it was fined.")   # a date written in words is found too
    assert g["events"][g["focus"]]["date"] == "Sept 27, 2022"
    assert [e["date"] for e in _graphic("On November second, twenty twenty, a warehouse closed.")["events"]][-2] == "Nov 2, 2020"


def test_a_staged_scene_put_on_the_board_no_longer_calls_its_evidence_a_reconstruction():
    paper = [{"type": "label", "text": "Reconstruction: Springfield, Ohio"}, {"type": "label", "text": "Reconstruction"},
             {"type": "tag", "value": 80, "prefix": "$", "text": "the final offer"}]
    items = shots.as_board({"kind": "scene", "paper": paper}, "say")["items"]
    assert [i.get("text") or i["label"] for i in items] == ["Springfield, Ohio", "the final offer"]


def test_the_plain_version_of_two_sides_keeps_both():
    pts = [{"side": "left", "text": t} for t in "abc"] + [{"side": "right", "text": "d"}]
    got = shots.fallback({"kind": "versus", "left": "Claim", "right": "Record", "points": pts}, "say", {})
    assert [p["text"] for p in got["points"]] == ["a", "d"]


@pytest.mark.parametrize("text,want", [
    ("$10-billion loss", (10, " billion", "loss")), ("The refit: minus $63M", (-63, "M", "The refit")), ("$1M+ a year", (1, "M+", "a year")),
    ("$7M. From where?", (7, "M", "From where?")), ("Loses about $5M a day", (5, "M", "Loses about $5M a day"))])
def test_a_big_figure_keeps_its_size_sign_and_plus_and_is_not_said_twice(text, want):
    n = variety._figure_item(text, text)
    assert (n["value"], n["suffix"], n["label"]) == want


def test_a_row_said_to_have_no_mark_is_not_ticked():
    rows = [{"text": "a", "mark": "tick"}, {"text": "b", "mark": "none"}, {"text": "c"}]
    got = _fix({"kind": "board", "items": [{"type": "list", "items": rows}]})["items"][0]["items"]
    assert [r["mark"] for r in got] == ["tick", "none", "tick"]


def test_two_people_never_end_on_one_spot_when_walks_fill_the_place():
    import math
    import random
    r, cast, cat = random.Random(5), {k: {"name": k} for k in "abcd"}, shots.catalogue()
    places = ("jet", "home", "restaurant", "interrogation", "aisle")
    for _ in range(1500):
        place = r.choice(places)
        marks, xy = cat["sets"][place], cat["spots"][place]
        people = [{"id": k, "mark": r.choice(marks), "pose": r.choice(["stand", "sit"]), "walk": {"to": r.choice(marks)}} for k in cast]
        shot = shots.fix_shot({"kind": "scene", "set": place, "cast": people}, cast, TITLES, 1)[0]
        for spots in ([a["mark"] for a in shot["cast"]], [(a.get("walk") or {}).get("to", a["mark"]) for a in shot["cast"]]):
            assert all(math.dist(xy[p], xy[q]) >= .5 for i, p in enumerate(spots) for q in spots[i + 1:]), shot["cast"]
        assert shots.fix_shot(copy.deepcopy(shot), cast, TITLES, 1)[0] == shot


def test_a_document_line_too_long_for_the_page_says_it_was_cut():
    fix = lambda t: _fix({"kind": "document", "style": "memo", "lines": [{"text": t}]})["lines"][0]["text"]
    long = fix("we expect the review to be over by spring " * 4)
    assert long.endswith("…") and len(long) <= 110
    assert fix("Pay by Friday.") == "Pay by Friday." and fix(long) == long   # the same at the next check
