from longform.segments import _drop_missing_photos


def test_a_missing_photos_caption_and_its_stamp_go_and_strike_targets_shift():
    items = [{"type": "note", "text": "Adam Aron", "_no_photo": True},
             {"type": "stamp", "text": "CEO"},
             {"type": "number", "value": 5},
             {"type": "note", "text": "a lot"},
             {"type": "strike", "target": 3}]
    out = _drop_missing_photos(items)
    assert [i["type"] for i in out] == ["number", "note", "strike"]
    assert out[2]["target"] == 1


def test_a_strike_aimed_at_a_missing_photo_goes_with_it():
    items = [{"type": "chart"}, {"type": "note", "text": "x", "_no_photo": True}, {"type": "note", "text": "y"}, {"type": "strike", "target": 1}]
    assert [i["type"] for i in _drop_missing_photos(items)] == ["chart", "note"]
