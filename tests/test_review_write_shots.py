"""Faults found reviewing what gets written and how each shot is specified (write, humanize, shots, variety,
fingerprint, competition, coverage, channel_stats): each test is one of them."""
import copy
import json
import re

import pytest

from longform import channel_stats, competition, coverage, fingerprint, humanize, llm, shots, variety, write
from longform.episode import Episode

CAST = {"ann": {"name": "Ann Lee"}, "bob": {"name": "Bob Ray"}}
TITLES = {"episode": "E", "chapters": ["A", "B"]}


def fix(shot, cast=None):
    return shots.fix_shot(copy.deepcopy(shot), cast or {}, TITLES, 1)[0]


def item(**it):
    out = fix({"kind": "board", "items": [it]})["items"]
    return out[0] if out else None


# ---------------------------------------------------------------- numbers never change

def test_a_blank_prefix_or_suffix_does_not_cost_a_number_its_size():
    n = item(type="number", value="$6.1B", prefix="", suffix="", label="revenue")
    assert (n["value"], n["prefix"], n["suffix"]) == (6.1, "$", "B")
    n = item(type="number", value="$6.1B", suffix=" a year")
    assert n["suffix"] == "B a year"
    n = item(type="number", value="6.1 billion", prefix="$", suffix="B")   # the size is there already
    assert (n["prefix"], n["suffix"]) == ("$", "B")
    got = shots.as_board({"paper": [{"type": "tag", "value": "$5B", "prefix": "$", "suffix": "", "text": "the price"}]}, "x")
    assert got["items"][0]["suffix"] == "B"


def test_a_hyphen_in_a_word_is_not_a_minus():
    assert item(type="number", value="-$125M")["value"] == -125


def test_a_year_is_not_counted_up_with_a_comma():
    assert item(type="number", value="mid-2010s", label="the peak") == {"type": "note", "text": "mid-2010s: the peak"}
    assert item(type="number", value=1995)["text"] == "1995"
    for n in ({"value": 1984, "label": "stores"}, {"value": 2000, "prefix": "$"}, {"value": "1,990", "label": "jobs"}, {"value": 2000, "suffix": "x"}):
        assert item(type="number", **n)["type"] == "number", n


def test_a_year_its_label_names_is_a_year():
    assert item(type="number", value=2008, label="the year it sank") == {"type": "note", "text": "2008: the year it sank"}
    for label in ("stores last year", "jobs cut in the year", "the last year"):
        assert item(type="number", value=2008, label=label)["type"] == "number", label


def test_a_model_name_is_not_an_amount():
    for name in ("F-150", "COVID-19", "A380", "Q3 2024"):
        assert item(type="number", value=name, label="sold")["text"] == f"{name} sold"
    for amount in ("x10", "$5-10B", "USD500", "-$125M", "about 40%"):
        assert item(type="number", value=amount, label="sold")["type"] == "number", amount
    assert shots.as_board({"paper": [{"type": "tag", "value": "F-150", "text": "best seller"}]}, "x")["items"][0]["text"] == "F-150 best seller"


def test_a_number_in_words_keeps_its_value():
    assert item(type="number", value="Zero", label="stores left")["text"] == "Zero stores left"
    p = fix({"kind": "scene", "set": "office", "paper": [{"type": "tag", "value": "Nobody", "text": "was paid", "on": "paid"}]})["paper"][0]
    assert p["text"] == "Nobody was paid" and p["on"] == "paid"


def test_a_cut_text_never_leaves_half_an_amount():
    assert shots._short("Paid for the whole chain $8.5 billion", 33) == "Paid for the whole chain"
    assert "$8.5 billion" in shots._clip_event("The chain is sold to investors for $8.5 billion in cash")
    assert "8.5" not in shots._clip_event("The chain of stores is sold to a group of outside investors for $8.5 billion in cash")
    assert shots._short("Sold for $8.5 billion", 60) == "Sold for $8.5 billion"
    assert shots._short("It has 40 stores across the country", 16) == "It has 40 stores"


def test_an_amounts_size_after_a_range_counts():
    assert shots._amount("3-4 million") == 3e6 and shots._amount("$5 to 6 billion") == 5e9
    assert shots._amount("10 trucks") == 10 and shots._amount("$1.5B") == 1.5e9


def test_a_pile_is_as_big_as_its_text_says():
    st = fix({"kind": "stack", "stacks": [{"label": "a", "value": 225, "text": "$225K"}, {"label": "b", "value": 1e10, "text": "$10B"}]})
    assert [s["value"] for s in st["stacks"]] == [225000, 1e10]
    assert fix({"kind": "scale", "amounts": [{"value": 282.8, "text": "$282.8B"}]})["amounts"][0]["value"] == pytest.approx(282.8e9)


def test_split_shares_keep_how_they_are_written():
    sp = fix({"kind": "split", "split": {"parts": [{"label": "The farmer", "value": "15¢"}, {"label": "The store", "value": 2}]}})
    assert sp["split"]["parts"][0]["text"] == "15¢"
    assert [x["amount"] for x in sp["items"]] == ["15¢", "2"]


# ---------------------------------------------------------------- content is kept

def test_focus_follows_its_event_when_one_before_it_is_dropped():
    ev = [{"date": "1980"}, {"date": "1985", "text": "a"}, {"date": "1990", "text": "b"}, {"date": "1995", "text": "c"}]
    t = fix({"kind": "timeline", "events": ev, "focus": 2})
    assert t["events"][t["focus"]]["text"] == "b"
    b = item(type="timeline", events=[["1980", ""], ["1985", "a"], ["1990", "b"]], focus=2)
    assert b["events"][b["focus"]][1] == "b"


def test_checking_a_chart_twice_keeps_its_highlight():
    c = fix({"kind": "chart", "points": [["1", 5], ["2", 6], ["3", 7]], "highlight": "3", "notes": [{"point": "3", "text": "peak"}]})
    assert c["highlight"] == 2 and fix(c) == c
    c = fix({"kind": "chart", "points": [["2004", 5], ["2005", 6]], "highlight": 2005})
    assert c["highlight"] == 1 and fix(c) == c and "indexed" not in c


def test_plain_text_where_a_list_belongs_is_one_line():
    assert fix({"kind": "desktop", "windows": [{"title": "Inbox", "lines": "One line"}]})["windows"][0]["lines"] == ["One line"]
    assert fix({"kind": "broadcast", "ticker": "Shares fall", "lines": "Breaking"})["ticker"] == ["Shares fall"]
    d = fix({"kind": "document", "lines": [["Booking fee", "$4"]], "stamp": {"text": "paid"}})
    assert d["lines"] == [{"text": "Booking fee", "amount": "$4"}] and d["stamp"] == "PAID"
    assert [r["text"] for r in item(type="list", items=[1, "two", {"label": "three"}])["items"]] == ["1", "two", "three"]


def test_two_sides_written_as_text():
    c = item(type="compare", left="1994: $8.4B", right="$320M")
    assert c["left"] == {"label": "1994", "value": "$8.4B"} and c["right"]["value"] == "$320M"


def test_empty_stickies_and_stamps_are_dropped_and_a_quote_field_is_read():
    assert item(type="stamp") is None
    assert item(type="sticky", quote="We were wrong", by="Ann")["text"] == "We were wrong"


def test_a_long_article_keeps_its_highlight():
    text = "First sentence, with nothing in it. " * 15 + "Then the board said no."
    a = item(type="article", source="The Paper", text=text, highlight="the board said no")
    assert a["highlight"] in a["text"] and len(a["text"]) <= 421 and a["text"].startswith("…")


def test_the_camera_follows_a_person_called_by_name():
    s = fix({"kind": "scene", "set": "office", "cast": [{"id": "ann", "face": "Bob Ray"}, {"id": "Bob Ray", "holds": "money"}],
             "camera": {"preset": "close", "subject": "Bob Ray"}, "paper": [{"type": "label", "text": "x", "place": "centre"}]}, CAST)
    assert s["camera"]["subject"] == "bob" and s["cast"][0]["face"] == "bob" and s["cast"][1]["holds"] == "cash"
    assert s["paper"][0]["place"] == "center"


def test_blueprint_arrows_may_name_zones_by_label():
    z = [{"id": 1, "label": "Door", "x": "0", "y": 0, "w": 20, "h": 10}, {"id": 2, "label": "Till", "x": 50, "y": 30, "w": 20, "h": 10}]
    b = fix({"kind": "blueprint", "zones": z, "arrows": [{"from": 1, "to": "Till"}], "notes": [{"zone": 2, "text": "pay"}], "highlight": 2})
    assert (b["arrows"][0]["from"], b["arrows"][0]["to"]) == ("1", "2") and b["highlight"] == "2" and b["notes"][0]["zone"] == "2"


def test_a_note_never_takes_the_place_of_a_quotes_speaker_or_an_articles_source():
    script = {"format": "one_object"}   # uses neither stickies nor articles nor strikes
    keep = [{"type": "sticky", "text": "We were wrong", "by": "Ann"}, {"type": "article", "text": "Short.", "source": "The Paper"},
            {"type": "strike", "text": "not quite."}]
    assert variety.enforce({"kind": "board", "items": keep}, script, "x", [])["items"] == keep
    got = variety.enforce({"kind": "board", "items": [{"type": "sticky", "text": "hello"}]}, script, "x", [])
    assert got["items"][0]["type"] == "note"


# ---------------------------------------------------------------- odd replies never stop the run

@pytest.mark.parametrize("shot", [{"kind": ["board"], "items": ["x"]}, {"kind": {"a": 1}}, {"kind": "scene", "cast": 3, "camera": []},
                                  {"kind": "board", "items": 3}, {"kind": "flow", "nodes": [{"id": {}}], "links": [{"from": []}]}])
def test_malformed_shots(shot):
    f = fix(shot, CAST)
    assert fix(f, CAST) == f
    shots.fallback(shot, "The words of the line", CAST)


def test_lint_survives_a_malformed_script(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("odd")
    beats = [{"say": "Sales rose to $5 billion in 1990.", "facts": [["f1"], 1], "shot": {"kind": "scene", "set": "office"}} for _ in range(3)]
    ep.save("script.json", {"title": "T", "cast": [], "thumbnail": "x", "chapters": [
        {"title": "A", "beats": beats}, {"title": "B", "beats": [{"id": "outro", "hold": "4 s", "say": "", "shot": {}}]}]})
    ep.save("research.json", [])
    shots.lint(ep)
    assert ep.load("script.json")["chapters"][1]["beats"][0]["hold"] == shots.OUTRO_SECONDS


def test_the_outline_is_put_in_shape():
    out = write._tidy_plan({"chapters": [{"title": "a"}, "x"], "cast": [{"name": "Ann Lee", "look": {}}], "thumbnail": "WOW",
                            "title": {"title": "T"}, "title_options": [{"title": "U"}, None]})
    assert out["cast"] == {"ann_lee": {"name": "Ann Lee", "look": {}}} and out["thumbnail"] == {"text": "WOW"}
    assert out["title"] == "T" and out["title_options"] == ["U"] and len(out["chapters"]) == 1
    with pytest.raises(RuntimeError):
        write._tidy_plan({"title": "T"})


# ---------------------------------------------------------------- the prompts agree with the code

def _named(text, start, end):
    part = text[text.index(start) + len(start):]
    return {x.strip(" .\n") for x in re.sub(r"\([^)]*\)", "", part[:part.index(end)]).split(",")}


def test_every_name_in_the_prompt_is_one_the_renderers_have():
    v, cat = write.VISUALS, shots.catalogue()
    assert _named(v, "POSE:", "Most move by themselves") == set(cat["poses"])
    assert _named(v, "TYPE: ", "camera preset:") == set(cat["props"])
    assert _named(v, "ICON: ", "Amounts from the fact sheet.\n  Several") == set(shots.icons())
    sets = v[v.index("SET and its MARKs"):v.index("Seats:")]
    for name, marks in cat["sets"].items():
        assert re.search(rf"\b{name}\b", sets), name
        for m in set(marks) - set(shots.BASE_MARKS):
            assert re.search(rf"\b{m}\b", sets), (name, m)
    for f in variety.FORMATS.values():
        assert set(f["sets"]) <= set(cat["sets"]) and set(f["items"]) <= cat["board"] and set(f["graphics"]) <= set(shots.GRAPHIC_KINDS)
    assert "up to 4) join" in v and shots.MAX_ROUTES == 4 and "(up to 6) light" in v and shots.MAX_COUNTRIES == 6


def test_the_years_that_get_an_old_picture_are_the_ones_the_writer_is_told():
    assert "before 2000 get the picture" in variety.outline_brief("x")
    assert variety.era_for_year(1999) == "vhs" and variety.era_for_year(2000) == ""


def test_the_title_rules_words_never_wear_out():
    titles = ["How X Made $5 Billion in 3 Years", "Why Y Actually Lost $2 Billion", "Z Actually Sold in 9 Years"]
    assert variety.overused_title_words(titles) == ["actually"]


def test_the_intro_is_never_asked_for_more_than_it_may_have():
    chs = [{"words": 70}, {"words": 200}, {"words": "about 100"}, {}]
    write.share_words(chs, 2660)
    assert chs[0]["words"] <= write.INTRO_WORDS
    assert abs(sum(c["words"] for c in chs) - 2660) <= 3
    fine = [{"words": 60}, {"words": 1300}, {"words": 1300}]
    write.share_words(fine, 2660)
    assert [c["words"] for c in fine] == [60, 1300, 1300]


# ---------------------------------------------------------------- titles, money, framing

def test_foreign_money_needs_money():
    for t in ("Inside the Euro Tunnel's $5 Billion Hole", "In 2004 Mark Zuckerberg quit", "it passed the 2 million mark",
              "In 1984 Marks & Spencer said no"):
        assert not write.foreign_money(t), t
    for t in ("5 million marks", "five million marks", "a 3 billion euro loan", "€5", "euros", "800M kr"):
        assert write.foreign_money(t), t


def test_long_units_are_caught_however_they_are_written():
    assert write.title_problem("How a 40-Month Strike Ate $2 Billion")
    assert not write.title_problem("Nike Lost $2 Billion in 48 Hours")
    assert write.title_problem(None)


def test_framing_is_lets_not_lets():
    calm = [{"say": "Hook.", "shot": {}}, {"say": "It worked well, and it lets banks do the same.", "shot": {}},
            {"say": "So who paid?", "shot": {}}, {"say": "", "shot": {"items": [{"type": "title"}]}}]
    assert write.intro_faults(calm) == []
    calm[1]["say"] = "Let’s look at the file."
    assert write.intro_faults(calm)


# ---------------------------------------------------------------- the humanizer and the fact-check

@pytest.mark.parametrize("old,new", [("twenty-three stores", "twenty-four stores"), ("in the 1990s", "in the 1980s"),
                                     ("it lost $5.9B", "it lost $59B"), ("it cost millions", "it cost billions"), ("sales doubled", "sales tripled")])
def test_a_changed_number_is_seen(old, new):
    assert humanize.problem(old, new, []) == "changed a number"
    assert humanize.problem(old, "And " + old, []) == ""


def test_until_is_not_a_word_to_keep():
    assert humanize.cues({"shot": {"paper": [{"on": "sold", "until": "next"}]}}) == ["sold"]


def test_a_corrected_line_keeps_its_pictures_on_time():
    b = {"say": "The chain was finally sold for a dollar", "shot": {"items": [{"type": "note", "text": "x", "on": "finally"},
                                                                              {"type": "note", "text": "y", "on": "dollar"}]}}
    write.reword(b, "The chain was sold for one dollar")
    assert b["shot"]["items"][0]["at"] == pytest.approx(3 / 8, abs=.01) and "at" not in b["shot"]["items"][1]
    write.reword(b, None)
    assert b["say"] == "The chain was sold for one dollar"


def _episode(tmp_path, monkeypatch, script, research=None):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    ep = Episode("ep")
    ep.save("script.json", script)
    ep.save("research.json", research or {})
    return ep


def test_the_factcheck_sees_a_sets_screen_and_a_null_takes_nothing_away(tmp_path, monkeypatch):
    shot = {"kind": "scene", "set": "newsroom", "opts": {"screen": "$4 A GALLON", "time": "night"}, "paper": [{"type": "label", "text": "a"}]}
    ep = _episode(tmp_path, monkeypatch, {"chapters": [{"title": "", "beats": [{"id": "b1", "say": "Fuel rose.", "shot": shot}]}]})
    asked = []

    def ask(system, user, **k):
        asked.append(user)
        return {"issues": [{"id": "b1", "say": None, "shot": {"paper": None, "opts": {"screen": "$5 A GALLON"}}}]}
    monkeypatch.setattr(llm, "ask_json", ask)
    write.factcheck(ep)
    got = ep.load("script.json")["chapters"][0]["beats"][0]["shot"]
    assert "$4 A GALLON" in asked[0]
    assert got["opts"] == {"screen": "$5 A GALLON", "time": "night"} and got["paper"] == shot["paper"]


@pytest.mark.parametrize("reply", [{"issues": None}, [], [{"id": "b1", "say": "New."}], {"verdict": "pass"}])
def test_the_factchecks_odd_replies(tmp_path, monkeypatch, reply):
    ep = _episode(tmp_path, monkeypatch, {"chapters": [{"title": "", "beats": [{"id": "b1", "say": "Old.", "shot": {}}]}]})
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: reply)
    write.factcheck(ep)
    assert ep.load("script.json")["chapters"][0]["beats"][0]["say"] == ("New." if reply and isinstance(reply, list) else "Old.")


def test_the_humanizers_reply_may_be_the_lines_alone(tmp_path, monkeypatch):
    ep = _episode(tmp_path, monkeypatch, {"chapters": [{"title": "", "beats": [{"id": "b1", "say": "It was sold.", "shot": {}}]}]})
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: [{"line": 0, "say": "They sold it."}])
    assert humanize.humanize(ep)["chapters"][0]["beats"][0]["say"] == "They sold it."


# ---------------------------------------------------------------- the script stage, with a made-up Claude

def _script(tmp_path, monkeypatch, chapter):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path / "eps")
    monkeypatch.setattr(variety, "STATE", tmp_path)
    monkeypatch.setattr(channel_stats, "STATE", tmp_path)
    ep = Episode("ep")
    ep.save("topic.json", {"topic": "A chain", "angle": ""})
    ep.save("research.json", {"facts": []})
    asked = []

    def ask(system, user, **k):
        text = llm._text_of(user)
        asked.append(text)
        if "Plan an episode of about" in text:
            return {"title": "How Acme Lost $5 Billion", "title_options": ["Acme's $5 Billion Hole"], "structure": ["x"],
                    "cast": [{"id": "ann", "name": "Ann"}], "thumbnail": {"text": "GONE FAST"}, "hook": "Acme lost it all.",
                    "chapters": [{"title": "Intro", "words": 70}, {"title": "One", "words": 200}, {"title": "Two", "words": 300}]}
        if "Write chapter" in text:
            return chapter(int(re.search(r"Write chapter (\d+)", text).group(1)))
        return []   # packaging, hook round: not what was asked for
    monkeypatch.setattr(llm, "ask_json", ask)
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "Acme lost five billion dollars.")
    monkeypatch.setattr(write, "_scout_photos", lambda *a: "")
    return ep, asked


def test_a_script_from_odd_replies(tmp_path, monkeypatch):
    def chapter(ci):
        beats = [{"id": "b1", "say": "Acme lost five billion dollars.", "shot": {}}]
        beats += [{"id": "b2", "say": "", "shot": {"items": [{"type": "title"}]}}] if ci == 0 else [{"id": "b2", "say": "word " * 3000, "shot": {}}]
        return beats if ci else {"beats": beats}   # the beats alone, as a list
    ep, asked = _script(tmp_path, monkeypatch, chapter)
    out = write.script(ep)
    ids = [b["id"] for c in out["chapters"] for b in c["beats"]]
    assert len(set(ids)) == len(ids) == 6
    intro = next(a for a in asked if "Write chapter 0" in a)
    assert f"at most {write.INTRO_WORDS} spoken words" in intro and "no fewer than" not in intro.split("Write chapter 0")[1]
    assert not any("Your draft had only" in a for a in asked)   # a short intro isn't padded


def test_a_chapter_that_never_came_stops_the_run(tmp_path, monkeypatch):
    ep, _ = _script(tmp_path, monkeypatch, lambda ci: {"say": "one beat alone, from a cut-off reply"} if ci else
                    {"beats": [{"say": "Acme lost it.", "shot": {}}, {"say": "", "shot": {"items": [{"type": "title"}]}}]})
    with pytest.raises(RuntimeError, match="chapter 1"):
        write.script(ep)
    assert ep.load("script.json")["_writing"]   # the next run picks up at that chapter


def test_topics_from_odd_replies(tmp_path, monkeypatch):
    monkeypatch.setattr("longform.episode.EPISODES", tmp_path)
    monkeypatch.setattr(variety, "STATE", tmp_path)
    monkeypatch.setattr(channel_stats, "STATE", tmp_path)
    monkeypatch.setattr(coverage, "available", lambda: False)
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: [{"topic": "A", "score": 3}, {"topic": "B", "score": "8/10"}, None])
    assert write.pick_topic(Episode("t"))["topic"] == "B"


# ---------------------------------------------------------------- history, YouTube and the channel's numbers

def test_distances_are_to_the_last_three_episodes():
    fp = {"choices": {}, "openers": ["a b"]}
    old = [{"slug": f"e{i}", "title": f"e{i}", "fingerprint": fp} for i in range(6)]
    assert {t for t, _ in fingerprint.report(fp, old)} == {"e3", "e4", "e5"}


def test_a_channel_that_hides_its_subscribers_is_no_breakout(monkeypatch):
    vid = lambda i, ch: {"id": i, "snippet": {"title": i, "channelId": ch, "channelTitle": ch, "publishedAt": "2026-01-01T00:00:00Z"},
                         "statistics": {"viewCount": "900000"}, "contentDetails": {"duration": "PT12M"}}

    def get(path, **k):
        return {"items": {"search": [{"id": {"videoId": "a"}}, {"id": {"videoId": "b"}}], "videos": [vid("a", "hidden"), vid("b", "small")],
                          "channels": [{"id": "hidden", "statistics": {"hiddenSubscriberCount": True}},
                                       {"id": "small", "statistics": {"subscriberCount": "1000"}}]}[path]}
    monkeypatch.setattr(coverage, "_get", get)
    assert [v["id"] for v in coverage.breakouts(["q"])] == ["b"]


def test_a_comment_without_text_is_not_fatal(monkeypatch):
    monkeypatch.setattr(coverage, "_get", lambda *a, **k: {"items": [{"snippet": {}}]})
    assert coverage.comments("x") == []


def test_competition_insights_are_an_object_or_nothing(monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: ["one", "two"])
    assert competition._insights({"topic": "t"}, [{"title": "v", "views": 1, "comments": [["good", 1]]}]) == {}


def test_channel_brief_quotes_what_was_said_and_lists_no_video_twice(tmp_path, monkeypatch):
    monkeypatch.setattr(channel_stats, "STATE", tmp_path)
    vids = [{"id": str(i), "title": f"{'abcdefgh'[i] * 12}", "views": 100 - i, "seconds": 900} for i in range(8)]
    (tmp_path / "channel-stats.json").write_text(json.dumps({"videos": vids}))
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "a.json").write_text(json.dumps({"title": "a" * 12, "hook": "The planned line.",
                                                              "lines": [{"start": 0, "seconds": 4, "say": "The spoken line."}]}))
    out = channel_stats.brief()
    assert "The spoken line." in out and "planned" not in out
    assert all(out.count(v["title"]) == 1 for v in vids)
    (tmp_path / "channel-stats.json").write_text('{"videos": [')
    assert channel_stats.brief() == ""


def test_the_device_rotates_like_the_other_choices(tmp_path, monkeypatch):
    monkeypatch.setattr(variety, "STATE", tmp_path)
    (tmp_path / "episodes.json").write_text(json.dumps([{"slug": "a", "device": "counter"}, {"slug": "b", "device": "jar"}]))
    said = variety.outline_brief("c")
    offered = dict(re.findall(r"^  (\w+): .*; its device: (.+)$", said, re.M))
    assert offered["trial"] == "meter" and offered["map_led"] == "clock" and offered["scene_led"] == "meter or clock"
    assert offered["ledger"] == "counter or jar"   # both used lately: all of the format's, never another format's


def test_a_device_the_format_does_not_use_is_replaced_by_one_it_does(tmp_path, monkeypatch):
    monkeypatch.setattr(variety, "STATE", tmp_path)
    out = {"format": "trial", "device": {"kind": "jar", "label": "x", "stops": [{"chapter": 1, "level": .5, "text": "1"}]}, "chapters": [{}, {}]}
    write.choose_variety(out, "s")
    assert out["device"]["kind"] in variety.FORMATS["trial"]["devices"] and out["device"]["stops"]


@pytest.mark.parametrize("raw,name", [
    ("Acme 10-K (8-K, 2022 comparatives) (secondary)", "Acme 10-K (8-K, 2022 comparatives)"),
    ("The Paper (via search summary; page returned 403)", "The Paper"), ("The Paper (June 2020; read via search summary)", "The Paper (June 2020)"),
    ("The Paper; via search summary", "The Paper"), ("The Paper (not independently opened), 2019", "The Paper, 2019"),
    ("The Paper (Associated Press)", "The Paper (Associated Press)"), ("Market Research Quarterly - May 2020", "Market Research Quarterly - May 2020"),
    ("Acme 8-K (June 18, 2020) via search summary; The Paper", "Acme 8-K (June 18, 2020); The Paper"),
    ("Acme 10-Q Q2; search summary of 10-Q Q1", "Acme 10-Q Q2; 10-Q Q1"), ("The Paper - The store that opened in 1950", "The Paper - The store that opened in 1950"),
    ("Prospectus (secondary offering)", "Prospectus (secondary offering)")])
def test_a_sources_working_notes_stay_out_of_its_name(raw, name):
    assert write.clean_source(raw)[0] == name


def test_an_older_fact_sheet_is_cleaned_and_keeps_the_note(tmp_path, monkeypatch):
    ep = _episode(tmp_path, monkeypatch, {}, {"facts": [{"id": "f1", "source": "The Paper (secondary)"}, {"id": "f2"}], "quotes": None})
    write.research(ep)
    assert ep.load("research.json")["facts"][0] == {"id": "f1", "source": "The Paper", "source_note": "secondary"}


def test_the_hook_examples_are_spelled_out():
    assert not any(re.search(r"\d", v) for v in variety.HOOKS.values())
