import pytest

from tubeforge.assets import rights


@pytest.mark.parametrize("path", [
    "new one/Music/Coldplay - Yellow.mp3", "new motin bg/clip1.mp4", "Assets/Character PNG/a.png", "_quarantine/assets/x.zip",
    "/home/u/data/assets-library/library/new one/Music/epic.mp3", "Assets/drive-download-2024/vibe/a.mp4",
])
def test_do_not_use_folders_are_blocked(path):
    assert rights.verdict(path) == "blocked"
    with pytest.raises(rights.RightsError):
        rights.assert_usable(path)


def test_generic_sfx_is_ok_and_avoided_folders_need_an_override():
    assert rights.verdict("NEW SFX ALL/Whoosh/a.wav") == "ok"
    rights.assert_usable("All sfx/Cinematic/hit.wav")
    with pytest.raises(rights.RightsError):
        rights.assert_usable("All sfx/Anime SFX/Anime woosh.wav")
    rights.assert_usable("All sfx/Anime SFX/Anime woosh.wav", allow_avoided=True)
    with pytest.raises(rights.RightsError):
        rights.assert_usable("new one/Fonts/Kruti Dev.ttf")


def test_traversal_is_blocked_and_blocked_wins_over_override():
    with pytest.raises(rights.RightsError):
        rights.assert_usable("All sfx/../../etc/passwd")
    with pytest.raises(rights.RightsError):
        rights.assert_usable("new motin bg/x.mp4", allow_avoided=True)
