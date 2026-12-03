"""story.reel_bed: the Kahani reel drone is available to Story Shorts through one Settings switch, off by default."""
import numpy as np
import pytest
import soundfile as sf

from tests.test_shorts_audio import _synthetic_narration
from tubeforge.core import runtime_settings as rs
from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
from tubeforge.rendering.shorts import audio

STARTS = (0.0, 4.0, 9.0, 14.0, 19.0, 24.0, 28.0)
TEMPLATES = ("hook", "big_stat", "before_after", "flow", "checklist", "terminal", "loop")


@pytest.fixture
def store(tmp_path, monkeypatch):
    store = rs.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(rs, "_shared", store)
    return store, Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth=AuthConfig(enabled=True))


def test_default_is_off_and_the_value_must_be_a_bool(store):
    runtime, settings = store
    assert audio._reel_bed_enabled() is False
    runtime.update("story.reel_bed", True, "test", settings)
    assert audio._reel_bed_enabled() is True
    with pytest.raises(rs.SettingError):
        runtime.update("story.reel_bed", "yes", "test", settings)


def _bed(tmp_path, name, **kwargs):
    mix = audio.master(_synthetic_narration(tmp_path, 30.0), STARTS, tmp_path / name, templates=TEMPLATES, title="Railway breach", sfx_enabled=False, **kwargs)
    return sf.read(mix.parent / "music-ducked.wav", dtype="float32")[0]


def test_switch_changes_only_the_synthesized_bed(store, tmp_path):
    runtime, settings = store
    standard = _bed(tmp_path, "standard")
    runtime.update("story.reel_bed", True, "test", settings)
    drone = _bed(tmp_path, "drone")
    assert drone.shape == standard.shape and not np.allclose(drone, standard)
    assert np.max(np.abs(drone)) > 0.001
    silent = _bed(tmp_path, "silent", bed=None)                      # an explicit silent bed stays silent whatever the switch says
    assert np.max(np.abs(silent)) == 0.0
