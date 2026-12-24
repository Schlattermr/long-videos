"""The packaging prompt offers a 3D scene as a thumbnail only together with the sets, poses and cast it can use."""
import pytest

from longform import competition, imagegen, llm, write


@pytest.mark.parametrize("images", [True, False])
def test_scenes_are_offered_only_with_their_menu(images, monkeypatch, tmp_path):
    asked = []

    def ask(system, prompt, **kw):
        asked.append(prompt)
        raise RuntimeError("stop here")
    monkeypatch.setattr(imagegen, "available", lambda: images)
    monkeypatch.setattr(llm, "ask_json", ask)
    monkeypatch.setattr(competition, "brief", lambda ep: "")
    write.packaging(None, {"title": "T", "cast": {"boss_x": {}}, "chapters": []}, "facts")
    reply = asked[0].split("Reply with JSON:")[1]
    assert (write.VISUALS in asked[0]) == ("boss_x" in asked[0]) == ("scene" in reply) == ('"shot"' in reply) == (not images)
    assert ("image_prompt" in reply) == images
    assert '"kind":"' + ("image|photo" if images else "scene|photo") + '"' in reply and '"photo_query"' in reply and '"number"' in reply
