"""A lone photo candidate is looked at too: taken unseen, one episode aired a glitched
'broken image' and a massage therapist who shared the CEO's name."""
from pathlib import Path
from longform import media


def _setup(monkeypatch, tmp_path, fits):
    f = tmp_path / "a.jpg"
    f.write_bytes(b"x")
    monkeypatch.setattr(media.photos, "download", lambda c, cache: f)
    monkeypatch.setattr(media.photos, "same_file", lambda c: c["title"])
    monkeypatch.setattr(media.photos, "fingerprint", lambda p: 1)
    monkeypatch.setattr(media.photos, "looks_same", lambda a, b: False)
    monkeypatch.setattr(media.llm, "available", lambda: True)
    monkeypatch.setattr(media.llm, "image_block", lambda p: {"type": "text", "text": "img"})
    asked = []
    monkeypatch.setattr(media.llm, "ask_json", lambda *a, **k: asked.append(1) or {"pick": 1, "fits": fits})
    beat = {"say": "Robert Allen ran Acme.", "visual": {"query": "Robert Allen Acme CEO"}}
    cands = [{"title": "Robert Allen, DC - Spring Valley Wellness", "source": "flickr"}]
    return beat, cands, asked


def test_lone_candidate_is_looked_at_and_refused(monkeypatch, tmp_path):
    beat, cands, asked = _setup(monkeypatch, tmp_path, False)
    assert media._choose(beat, cands, set(), []) == (None, None)
    assert asked


def test_lone_candidate_kept_when_it_fits(monkeypatch, tmp_path):
    beat, cands, asked = _setup(monkeypatch, tmp_path, True)
    c, f = media._choose(beat, cands, set(), [])
    assert c["title"].startswith("Robert Allen") and asked


def test_broken_image_is_never_a_candidate(monkeypatch, tmp_path):
    beat, _, asked = _setup(monkeypatch, tmp_path, True)
    assert media._choose(beat, [{"title": "Boston Skyline: broken image", "source": "flickr"}], set(), []) == (None, None)
