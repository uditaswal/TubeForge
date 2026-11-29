import hashlib

import pytest

from tubeforge.reference.checksums import verify_manifest


def test_verifies_listed_files_and_only_lists_verified_files(tmp_path):
    (tmp_path / "final.mp4").write_bytes(b"video")
    (tmp_path / "script.json").write_text("{}")
    digest = hashlib.sha256(b"video").hexdigest()
    (tmp_path / "SHA256SUMS").write_text(f"{digest}  final.mp4\n")
    assert verify_manifest(tmp_path) == {"final.mp4": digest}
    (tmp_path / "final.mp4").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum mismatch"):
        verify_manifest(tmp_path)


@pytest.mark.parametrize("name", ["../outside", "/etc/passwd", "dir/../outside"])
def test_rejects_unsafe_paths(tmp_path, name):
    (tmp_path / "SHA256SUMS").write_text(f"{'0' * 64}  {name}\n")
    with pytest.raises(ValueError, match="unsafe"):
        verify_manifest(tmp_path)


def test_rejects_symlinks_and_duplicate_entries(tmp_path):
    (tmp_path / "real").write_bytes(b"x")
    (tmp_path / "link").symlink_to(tmp_path / "real")
    digest = hashlib.sha256(b"x").hexdigest()
    (tmp_path / "SHA256SUMS").write_text(f"{digest}  link\n")
    with pytest.raises(ValueError, match="symlink"):
        verify_manifest(tmp_path)
    (tmp_path / "SHA256SUMS").write_text(f"{digest}  real\n{digest}  real\n")
    with pytest.raises(ValueError, match="duplicate"):
        verify_manifest(tmp_path)
