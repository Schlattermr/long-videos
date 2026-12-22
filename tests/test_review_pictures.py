"""Photos (search, licences, download, choice) and the investigation board's data."""
import json
from io import BytesIO

import numpy as np
import pytest
import requests
from PIL import Image

from longform import imagegen, media, photos, segments


class Reply:
    def __init__(self, content=b"", code=200, body=None):
        self.content, self.status_code, self.headers, self._body, self.ok = content, code, {}, body, code < 400

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def json(self):
        return self._body


def picture(im, fmt="PNG", **k):
    b = BytesIO()
    im.save(b, fmt, **k)
    return b.getvalue()


def fetched(monkeypatch, tmp_path, content, name="x"):
    monkeypatch.setattr(photos, "_get", lambda *a, **k: Reply(content))
    return photos.download({"url": f"https://example.org/{name}"}, tmp_path)


# ---- photos.py

def commons_page(licence, **ii):
    return {"title": "File:A shop.jpg", "imageinfo": [{"width": 2000, "height": 1500, "url": "https://upload.wikimedia.org/wikipedia/commons/a/ab/A_shop.jpg",
                                                       "descriptionurl": "page", "extmetadata": {"LicenseShortName": {"value": licence}}, **ii}]}


@pytest.mark.parametrize("licence,sa,ok", [
    ("CC BY 4.0", False, True), ("CC0", False, True), ("Public domain", False, True), ("CC BY-SA 4.0", False, False),
    ("CC BY-SA 4.0", True, True), ("CC BY-NC 2.0", True, False), ("CC BY-ND 2.0", True, False), ("CC BY-NC-SA 3.0", True, False)])
def test_only_licences_that_allow_this_use(licence, sa, ok):
    assert bool(photos._commons_files([commons_page(licence)], 5, sa)) is ok


def test_a_wikipedia_photo_is_credited_by_its_own_name():
    page = commons_page("CC BY 4.0")
    page["imageinfo"][0]["extmetadata"]["Artist"] = {"value": "<a>Ann\n Lee</a>"}
    c = photos._commons_files([page], 1, False, prefix="Some Company: ")[0]
    assert c["title"] == "Some Company: A shop"
    assert photos.credit(c) == '"A shop" by Ann Lee, CC BY 4.0'


@pytest.mark.parametrize("value,name", [
    ('Unknown author<span style="display: none;">Unknown author</span>', "unknown"), ("Unknown authorUnknown author", "unknown"),
    ("", "unknown"), ("<a href='x'>Ann Lee</a>", "Ann Lee"), ("Anna", "Anna"), ("Unknown Pleasures Studio", "Unknown Pleasures Studio")])
def test_the_author_is_named_once_or_not_at_all(value, name):
    assert photos._artist(value) == name
    assert "nknown author" not in photos.credit({"title": "T", "creator": photos._artist(value), "license": "CC BY 4.0"})


def test_one_file_under_two_spellings_is_one_picture():
    a = {"url": "https://upload.wikimedia.org/wikipedia/commons/e/ea/Ship_%282019%29.jpg"}
    b = {"url": "https://upload.wikimedia.org/wikipedia/commons/thumb/e/ea/Ship_(2019).jpg/960px-Ship_(2019).jpg"}
    assert photos.same_file(a) == photos.same_file(b)


def test_downloads_are_upright_opaque_and_big_enough(monkeypatch, tmp_path):
    exif = Image.Exif()
    exif[274] = 6
    f = fetched(monkeypatch, tmp_path, picture(Image.new("RGB", (1600, 900), "red"), "JPEG", exif=exif), "turned")
    assert Image.open(f).size == (900, 1600)
    f = fetched(monkeypatch, tmp_path, picture(Image.new("RGBA", (900, 900), (0, 0, 0, 0))), "clear")
    assert min(Image.open(f).getpixel((5, 5))) > 250
    grey = np.full((900, 900), 32768, "uint16")
    f = fetched(monkeypatch, tmp_path, picture(Image.fromarray(grey)), "grey16")
    assert abs(Image.open(f).getpixel((5, 5))[0] - 128) < 4
    assert fetched(monkeypatch, tmp_path, picture(Image.new("RGB", (80, 60))), "tiny") is None
    assert fetched(monkeypatch, tmp_path, b"<html>", "page") is None
    assert not list(tmp_path.glob("*.part"))


def test_a_dropped_connection_is_tried_again(monkeypatch):
    calls = []

    def get(*a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise requests.ConnectionError("reset")
        return Reply(b"ok")
    monkeypatch.setattr(photos.requests, "get", get)
    monkeypatch.setattr(photos.time, "sleep", lambda s: None)
    assert photos._get("https://example.org/a", {}, {}).content == b"ok"
    calls.clear()
    with pytest.raises(requests.ConnectionError):   # a slow site is asked once only
        photos._get("https://example.org/a", {}, {}, tries=1)


def test_a_refused_openverse_key_searches_without_one(monkeypatch):
    monkeypatch.setenv("OPENVERSE_CLIENT_ID", "a")
    monkeypatch.setenv("OPENVERSE_CLIENT_SECRET", "b")
    monkeypatch.setattr(photos, "_token", {"value": None, "until": 0})
    monkeypatch.setattr(photos.requests, "post", lambda *a, **k: Reply(code=401))
    assert "Authorization" not in photos._openverse_headers()


# ---- media.py

@pytest.mark.parametrize("query,title", [
    ("McDonald's restaurant Chicago", "McDonald's in Chicago"), ("McDonald's restaurant Chicago", "McDonalds Chicago"),
    ("Citroën factory Paris", "Citroen factory"), ("L'Oréal headquarters Paris", "Siège de L'Oréal"),
    ("Coca-Cola plant Atlanta", "Old Coca-Cola plant"), ("Ann Lee portrait", "Ann Lee's talk")])
def test_names_with_marks_are_found_in_titles(query, title):
    assert media.named(query)[0] in media.words(title)


class Ep:
    def __init__(self, folder, beats, files=None):
        self.dir, self.slug = folder, "t"
        self.files = {"script.json": {"title": "T", "chapters": [{"title": "C", "beats": beats}]}, **(files or {})}

    def has(self, n):
        return n in self.files

    def load(self, n):
        return self.files[n]

    def save(self, n, d):
        self.files[n] = json.loads(json.dumps(d))

    def beats(self):
        return [(0, i, b) for i, b in enumerate(self.files["script.json"]["chapters"][0]["beats"])]


@pytest.fixture
def gathered(monkeypatch, tmp_path):
    asked = []

    def search(q, n=6, **k):
        asked.append(q)
        return [{"url": f"https://example.org/{q}{i}", "title": q, "creator": "A", "license": "CC BY 4.0", "landing": f"{q}{i}"} for i in range(4)]

    def download(c, folder):
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / (c["landing"].replace(" ", "_") + ".jpg")
        seed = sum(map(ord, c["landing"] * 3)) * 7919
        Image.fromarray(np.random.default_rng(seed).integers(0, 255, (9, 9, 3), "uint8")).resize((400, 400)).save(f)
        return f
    monkeypatch.setattr(photos, "search", search)
    monkeypatch.setattr(photos, "download", download)
    monkeypatch.setattr(media.llm, "available", lambda: True)
    monkeypatch.setattr(media.llm, "image_block", lambda f: {})
    monkeypatch.setattr("longform.footage.gather", lambda ep: {})
    return asked


def photo_beat(query, **k):
    return {"id": "b1", "say": "x", "shot": {"kind": "board", "items": [{"type": "photo", "query": query, **k}]}}


def test_a_changed_script_gets_a_new_photo(gathered, monkeypatch, tmp_path):
    monkeypatch.setattr(media.llm, "ask_json", lambda *a, **k: {"pick": 1, "fits": True})
    ep = Ep(tmp_path, [photo_beat("Ann Lee")])
    first = dict(media.gather(ep))
    gathered.clear()
    assert media.gather(ep) == first and not gathered   # the same script: kept
    ep.files["script.json"]["chapters"][0]["beats"] = [photo_beat("Bob Roe")]
    assert next(iter(media.gather(ep).values()))["landing"].startswith("Bob Roe")


def test_the_broader_search_is_tried_when_none_of_the_first_fit(gathered, monkeypatch, tmp_path):
    monkeypatch.setattr(media.llm, "ask_json", lambda s, blocks, **k: {"pick": 1, "fits": "Photo 1: Big Arena" in str(blocks)})
    ep = Ep(tmp_path, [photo_beat("Ann Lee Stadium", alt_queries=["Big Arena"])])
    assert next(iter(media.gather(ep).values()))["landing"].startswith("Big Arena")


def test_a_photo_nobody_looked_at_must_name_its_subject(gathered, monkeypatch, tmp_path):
    def down(*a, **k):
        raise RuntimeError("no answer")
    monkeypatch.setattr(media.llm, "ask_json", down)
    wrong = [{"url": "u", "title": "Harbour at night", "landing": "l", "license": "CC0", "creator": ""}]
    media._cache = tmp_path
    assert media._choose({"visual": {"query": "Ann Lee"}}, wrong, set(), []) == (None, None)
    right = [dict(wrong[0], title="Ann Lee in 2010")]
    assert media._choose({"visual": {"query": "Ann Lee"}}, right, set(), [])[0]["title"] == "Ann Lee in 2010"


# ---- imagegen.py

def test_a_long_idea_never_pushes_out_the_no_text_rules():
    p = imagegen.prompt_for("a very long idea " * 300)
    assert len(p) <= 2048 and p.endswith(imagegen.NEVER + ".")


def test_an_error_page_is_not_saved_as_a_picture(monkeypatch, tmp_path):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "x")
    monkeypatch.setattr(requests, "post", lambda *a, **k: Reply(b"<html>busy</html>"))
    with pytest.raises(Exception):
        imagegen.generate("p", tmp_path / "a.jpg")
    assert not (tmp_path / "a.jpg").exists()


# ---- the board's data (segments.py)

def board(items, say="", seconds=6.0, words=(), index=None, monkeypatch=None, tmp_path=None):
    monkeypatch.setattr(segments, "_hidden", lambda ep: set())
    ep = Ep(tmp_path, [], {"audio/timing.json": {"b": {"words": [list(w) for w in words]}}, "media/index.json": index or {}})
    seg = {"kind": "board", "start": 0, "frames": round(seconds * segments.FPS),
           "beats": [("b", {"say": say, "shot": {"kind": "board", "items": items}}, {"start": 0, "seconds": seconds, "chapter": 0})]}
    return segments.board_data(ep, seg, None)[0]["beats"][0]["items"]


def test_a_crossed_out_claim_stays_crossed_out(monkeypatch, tmp_path):
    got = board([{"type": "note", "text": "They found cheap fuel."}, {"type": "strike", "text": "not quite."}, {"type": "note", "text": "They paid in full."}],
                "They did not find cheap fuel.", monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert [x["type"] for x in got] == ["panel", "strike", "note"]


def test_the_licence_on_a_photo_is_never_cut(monkeypatch, tmp_path):
    credit = '"' + "A long title " * 5 + '" by Somebody Withaname, CC BY-SA 4.0'
    got = board([{"type": "photo", "query": "x"}], index={"b:0": {"file": "media/a.jpg", "credit": credit, "needs_credit": True}},
                monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert got[0]["credit"].endswith('" by Somebody Withaname, CC BY-SA 4.0') and len(got[0]["credit"]) <= 90


def test_items_are_seen_before_the_beat_ends_and_marks_come_after_what_they_mark(monkeypatch, tmp_path):
    words = [("one", .2), ("no", .3), ("last", 2.9)]
    got = board([{"type": "number", "value": 5, "on": "one"}, {"type": "number", "value": 6, "on": "last"}], seconds=3.1, words=words,
                monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert got[1]["at"] <= 3.1 - segments.LAST_LOOK + .001
    got = board([{"type": "number", "value": 5, "on": "last"}, {"type": "stamp", "text": "NO", "on": "no"}], words=words,
                monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert got[1]["at"] >= got[0]["at"] + .4


@pytest.mark.parametrize("value,say,year", [("2008", "", True), (1999, "It closed in nineteen ninety nine.", True), (1999, "It had two thousand shops.", False),
                                            ("2,008", "", False), ("$2008", "", False), (12, "", False)])
def test_a_year_is_not_written_with_a_comma(value, say, year, monkeypatch, tmp_path):
    got = board([{"type": "number", "value": value, "label": "x"}], say, monkeypatch=monkeypatch, tmp_path=tmp_path)
    assert bool(got[0].get("year")) is year


def test_signs_and_names_in_a_written_number():
    def fill(v):
        q = {"type": "number", "value": v}
        segments._fill(q, {"chapters": [], "episode": ""}, 0)
        return q
    q = fill("-$63M")
    assert (q["value"], q["prefix"], q["suffix"]) == (-63, "$", "M")
    assert fill("F-150")["type"] == "note"   # it was shown as "-F150"
