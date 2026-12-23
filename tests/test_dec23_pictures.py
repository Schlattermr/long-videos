"""Photos and archive film: sites that hang, links that are dead, and pictures turned away or shown twice by their names."""
import time
from io import BytesIO

import pytest
import requests
from PIL import Image

from longform import footage, media, photos

WM = "https://upload.wikimedia.org/wikipedia/commons"


class Reply:
    def __init__(self, content=b"", code=200):
        self.content, self.status_code, self.headers = content, code, {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Client Error")


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for name in ("_cool", "_last", "_dropped"):
        monkeypatch.setattr(photos, name, {}, raising=False)
    monkeypatch.setattr(photos, "_dead", set(), raising=False)
    monkeypatch.setattr(photos.time, "sleep", lambda s: None)


def jpeg(size=(1280, 900)):
    b = BytesIO()
    Image.new("RGB", size, "red").save(b, "JPEG")
    return b.getvalue()


def test_a_site_that_hangs_is_left_alone(monkeypatch, tmp_path):
    """Each picture was asked for at every width, twice, 30 s each time: minutes a picture, hours an episode."""
    calls = []

    def get(url, **k):
        calls.append(url)
        raise requests.Timeout("no answer")
    monkeypatch.setattr(photos.requests, "get", get)
    for i in range(10):
        assert photos.download({"url": f"{WM}/a/ab/Shop_{i}.jpg"}, tmp_path) is None
    assert len(calls) == 4   # two requests, each tried twice


def test_one_dropped_request_does_not_close_a_site(monkeypatch):
    answers = [requests.Timeout(), requests.Timeout(), Reply(b"ok")] * 3

    def get(url, **k):
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a
    monkeypatch.setattr(photos.requests, "get", get)
    for _ in range(3):
        with pytest.raises(requests.Timeout):
            photos._get("https://example.org/a", {}, {})
        assert photos._get("https://example.org/a", {}, {}).content == b"ok"


def test_a_dead_link_is_followed_once(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(photos.requests, "get", lambda url, **k: calls.append(url) or Reply(code=404))
    c = {"url": f"{WM}/thumb/a/ab/Ship.webp/1280px-Ship.webp"}
    assert photos.download(c, tmp_path) is None
    n = len(calls)
    assert photos.download(c, tmp_path) is None and len(calls) == n


def test_a_picture_missed_while_a_site_refused_is_asked_for_again(monkeypatch, tmp_path):
    monkeypatch.setattr(photos.requests, "get", lambda url, **k: Reply(code=429))
    c = {"url": f"{WM}/a/ab/Ship.jpg"}
    assert photos.download(c, tmp_path) is None
    photos._cool.clear()
    monkeypatch.setattr(photos.requests, "get", lambda url, **k: Reply(jpeg()))
    assert photos.download(c, tmp_path)


def test_429_in_a_file_name_is_not_a_refusal(monkeypatch, tmp_path):
    original = f"{WM}/a/ab/Shop_(4290503).jpg"

    def get(url, **k):
        if url == original:
            return Reply(jpeg())
        r = Reply(b"<html>")   # a thumbnail that isn't a picture
        r.raise_for_status = lambda: (_ for _ in ()).throw(requests.HTTPError(f"410 Gone for url: {url}"))
        return r
    monkeypatch.setattr(photos.requests, "get", get)
    assert photos.download({"url": original}, tmp_path)


def test_a_long_file_name_has_a_short_thumbnail_name():
    long = "A_" + "very_" * 35 + "long_name"
    assert photos.sized(f"{WM}/a/ab/{long}.jpg", 2000) == f"{WM}/thumb/a/ab/{long}.jpg/1920px-thumbnail.jpg"
    assert photos.sized(f"{WM}/a/ab/{long}.tif", 2000) == f"{WM}/thumb/a/ab/{long}.tif/lossy-page1-1920px-thumbnail.tif.jpg"
    assert photos._smaller(photos.sized(f"{WM}/a/ab/{long}.jpg", 1280))[-1] == f"{WM}/a/ab/{long}.jpg"
    # measured as the site does: in bytes, on the name itself, not its %-escaped form
    accents = "%C3%A9" * 70
    assert "thumbnail" not in photos.sized(f"{WM}/a/ab/{accents}.jpg", 2000)


def test_a_photo_and_its_cropped_copy_are_one_picture():
    key = lambda n: photos.same_file({"url": f"{WM}/a/ab/{n}"})
    assert key("Ship_sideview.jpg") == key("Ship_sideview_(cropped).jpg") == key("Ship_sideview_%28cropped_2%29.jpg")
    assert key("Ship_sideview.jpg") != key("Ship_sideview_(2).jpg") != key("Cropped_wheat.jpg")


def test_the_building_itself_is_found_for_a_headquarters():
    title = "Federal Example Commission: Federal Example Commission Building, 2012"
    assert not media.named_after("commission", title, "Federal Example Commission headquarters")
    assert media.named_after("lee", "Lee Center for the Arts", "Ann Lee")
    assert media.named_after("lee", "Lee Hospital", "Lee headquarters")


def film_reply(chunks):
    class R:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_content(self, n): return chunks()
        def json(self):
            return {"metadata": {"collection": "prelinger"}, "files": [{"name": "a.mp4", "size": "50000000", "height": "480"}]}
    return R()


def test_a_film_that_only_trickles_in_is_given_up(monkeypatch, tmp_path):
    now = [0.0]

    def chunks():
        for _ in range(1000):
            now[0] += 10
            yield b"x"
    monkeypatch.setattr(time, "time", lambda: now[0])
    monkeypatch.setattr(footage.requests, "get", lambda *a, **k: film_reply(chunks))
    with pytest.raises(RuntimeError, match="too slow"):
        footage.fetch({"identifier": "x", "title": "X"}, tmp_path / "c.mp4")
    assert now[0] <= footage.FETCH_SECONDS + 10 and not list(tmp_path.iterdir())


def test_film_never_holds_up_the_episode(monkeypatch, tmp_path):
    import json
    beats = [{"say": "A line.", "shot": {"kind": "footage", "query": f"harbour {i}"}} for i in range(5)]

    class Ep:
        dir, files = tmp_path, {"script.json": {"chapters": [{"beats": beats}]}}
        def has(self, n): return n in self.files
        def load(self, n): return self.files[n]
        def save(self, n, d): self.files[n] = json.loads(json.dumps(d))
        def path(self, *p):
            f = tmp_path.joinpath(*p)
            f.parent.mkdir(parents=True, exist_ok=True)
            return f
    now = [0.0]

    def fetch(item, dest, need):
        now[0] += 200
        raise RuntimeError("too slow")
    monkeypatch.setattr(time, "time", lambda: now[0])
    monkeypatch.setattr(footage, "search", lambda q: [{"identifier": f"{q}-{i}"} for i in range(6)])
    monkeypatch.setattr(footage, "fetch", fetch)
    ep = Ep()
    footage.gather(ep)
    assert now[0] <= footage.TOTAL_SECONDS + 200
    assert all(b["shot"]["kind"] == "board" for b in ep.files["script.json"]["chapters"][0]["beats"])
