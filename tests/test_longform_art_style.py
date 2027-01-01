import pytest

from tubeforge.pipeline import longform_tech as lf


def test_a_named_art_style_supplies_the_shared_picture_rules():
    assert "white (#ffffff)" in lf.art_style({"art_style": "white-editor"})
    assert lf.art_style({"art_style": "white-editor", "board_style": "own rules"}) == "own rules"
    with pytest.raises(lf.LongformError):
        lf.art_style({"art_style": "unknown"})
