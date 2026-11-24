"""Stable identities distinguish source moments while surviving packaging edits."""
import pytest

from tubeforge.pipeline.clip_identity import identity, inherited_identity

SOURCE = {"id": "ZIPCptw_Otg", "url": "https://www.youtube.com/live/ZIPCptw_Otg"}


def test_url_aliases_and_equivalent_timestamps_have_the_same_identity():
    first = identity(SOURCE, {"start_time": "01:02.125", "end_time": "01:30"})
    for url in ("https://youtu.be/ZIPCptw_Otg", "https://m.youtube.com/watch?v=ZIPCptw_Otg"):
        assert identity({**SOURCE, "url": url}, {"start_time": 62.125, "end_time": 90}) == first
    assert first["anchor_ranges_us"] == [[62_125_000, 90_000_000]]


def test_source_order_and_subframe_range_changes_are_distinct():
    candidate = {"source_ranges": [[20, 25], [10, 15]]}
    first = identity(SOURCE, candidate)
    assert identity(SOURCE, {"source_ranges": [[10, 15], [20, 25]]}) != first
    assert identity({**SOURCE, "id": "another"}, candidate) != first
    assert identity({**SOURCE, "url": "https://vimeo.com/video"}, candidate) != first
    assert identity(SOURCE, {"source_ranges": [[20.000001, 25], [10, 15]]}) != first


def test_saved_anchor_survives_renumbering_encoded_bytes_and_edited_ranges():
    candidate = {"start_time": "00:10", "end_time": "00:40"}
    saved = identity(SOURCE, candidate)
    entry = {**saved, "name": "clip_001", "checksum_sha256": "old", "candidate": candidate}
    changed = {**entry, "name": "clip_009", "checksum_sha256": "new", "candidate": {"start_time": "00:11", "end_time": "00:39", "hook_title": "New"}}
    assert inherited_identity(changed, SOURCE) == saved
    assert inherited_identity({"candidate": candidate}, SOURCE) == saved


@pytest.mark.parametrize("candidate", [
    {}, {"start_time": 0, "end_time": 0}, {"start_time": 20, "end_time": 10},
    {"start_time": "NaN", "end_time": 5}, {"start_time": 0, "end_time": "Infinity"},
    {"start_time": -1, "end_time": 5}, {"start_time": "00:60", "end_time": 90},
    {"start_time": True, "end_time": 5}, {"source_ranges": []},
    {"source_ranges": [[0, 10], [20, 19]]},
])
def test_invalid_ranges_never_get_a_plausible_identity(candidate):
    with pytest.raises(ValueError):
        identity(SOURCE, candidate)


@pytest.mark.parametrize("field,value", [
    ("clip_id", "clip-" + "0" * 64), ("identity_version", "other"),
    ("source_identity", "youtube:another"), ("anchor_ranges_us", [[1, 2]]),
])
def test_saved_identity_is_validated(field, value):
    entry = identity(SOURCE, {"start_time": 10, "end_time": 20})
    entry[field] = value
    with pytest.raises(ValueError):
        inherited_identity(entry, SOURCE)
