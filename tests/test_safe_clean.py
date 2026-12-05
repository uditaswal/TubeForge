"""scripts/safe_clean.py: only scratch paths can be deleted; protected data never.

Every test builds a fake repository and fake home under tmp_path and passes it
in through Roots, so nothing here touches the real data/ directory.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "safe_clean.py"


def _load_module():
    name = "safe_clean_under_test"
    spec = importlib.util.spec_from_file_location(name, SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module  # dataclasses looks the module up while executing it
    spec.loader.exec_module(module)
    return module


safe_clean = _load_module()


@pytest.fixture
def fake(tmp_path):
    repo = tmp_path / "repo"
    home = tmp_path / "home"
    for rel in (
        "data/tmp",
        "data/scratch",
        "data/proofs/shantanu_v4",
        "data/cache",
        "data/library",
        "data/hosted",
        "data/music",
        "data/reference-reels",
        "data/backups",
    ):
        (repo / rel).mkdir(parents=True)
    (repo / "data/proofs/shantanu_v4/final.mp4").write_bytes(b"proof")
    (repo / "data/tubeforge.db").write_bytes(b"db")
    (repo / "data/tubeforge.db-wal").write_bytes(b"wal")
    (home / "tmp").mkdir(parents=True)
    return safe_clean.Roots(repo=repo, home=home)


def _scratch_dir(fake, name="old-render"):
    folder = fake.repo / "data/tmp" / name
    folder.mkdir(parents=True)
    (folder / "frame.png").write_bytes(b"x" * 10)
    (folder / "sub").mkdir()
    (folder / "sub" / "clip.mp4").write_bytes(b"y" * 20)
    return folder


def test_symlink_into_protected_dir_is_refused(fake):
    proof = fake.repo / "data/proofs/shantanu_v4"
    link = fake.repo / "data/tmp/link-to-proof"
    link.symlink_to(proof, target_is_directory=True)

    assert safe_clean.main(["--yes", str(link)], roots=fake) == 2
    assert safe_clean.main(["--yes", str(link / "final.mp4")], roots=fake) == 2
    assert (proof / "final.mp4").read_bytes() == b"proof"
    assert link.is_symlink()


def test_symlinked_scratch_folder_pointing_at_protected_is_refused(fake):
    # A scratch link whose target is the protected folder itself.
    link = fake.repo / "data/scratch/shortcut"
    link.symlink_to(fake.repo / "data/proofs", target_is_directory=True)

    assert safe_clean.main(["--yes", str(link)], roots=fake) == 2
    assert (fake.repo / "data/proofs/shantanu_v4/final.mp4").exists()


def test_folder_containing_a_symlink_into_protected_is_refused_whole(fake):
    folder = _scratch_dir(fake, "job-1")
    (folder / "pointer").symlink_to(fake.repo / "data/proofs", target_is_directory=True)

    assert safe_clean.main(["--yes", str(folder)], roots=fake) == 2
    assert (folder / "frame.png").exists()
    assert (fake.repo / "data/proofs/shantanu_v4/final.mp4").exists()


@pytest.mark.parametrize(
    "rel",
    [
        "data/proofs",
        "data/proofs/shantanu_v4",
        "data/proofs/shantanu_v4/final.mp4",
        "data/cache",
        "data/library",
        "data/hosted",
        "data/music",
        "data/reference-reels",
        "data/backups",
        "data/tubeforge.db",
        "data/tubeforge.db-wal",
    ],
)
def test_protected_paths_are_refused(fake, rel):
    target = fake.repo / rel
    assert safe_clean.main(["--yes", str(target)], roots=fake) == 2
    assert target.exists()


def test_scratch_root_itself_is_refused(fake):
    assert safe_clean.main(["--yes", str(fake.repo / "data/tmp")], roots=fake) == 2
    assert (fake.repo / "data/tmp").is_dir()


def test_path_outside_scratch_is_refused(fake):
    outside = fake.repo / "scripts"
    outside.mkdir()
    (outside / "keep.py").write_text("x")
    assert safe_clean.main(["--yes", str(outside / "keep.py")], roots=fake) == 2
    assert (outside / "keep.py").exists()


def test_scratch_deletion_works_with_yes(fake):
    folder = _scratch_dir(fake)
    loose = fake.repo / "data/tmp/loose.txt"
    loose.write_text("scratch")
    home_scratch = fake.home / "tmp" / "gone"
    home_scratch.mkdir()
    (home_scratch / "a.bin").write_bytes(b"z")

    code = safe_clean.main(["--yes", str(folder), str(loose), str(home_scratch)], roots=fake)

    assert code == 0
    assert not folder.exists()
    assert not loose.exists()
    assert not home_scratch.exists()
    assert (fake.repo / "data/proofs/shantanu_v4/final.mp4").exists()


def test_dry_run_deletes_nothing(fake, capsys):
    folder = _scratch_dir(fake)

    code = safe_clean.main([str(folder)], roots=fake)

    assert code == 0
    assert (folder / "sub" / "clip.mp4").exists()
    assert "DRY RUN" in capsys.readouterr().out


def test_one_refused_path_blocks_the_whole_call(fake):
    folder = _scratch_dir(fake)
    protected = fake.repo / "data/proofs/shantanu_v4"

    code = safe_clean.main(["--yes", str(folder), str(protected)], roots=fake)

    assert code == 2
    assert folder.exists()
    assert (protected / "final.mp4").exists()


def test_missing_path_is_refused(fake):
    assert safe_clean.main(["--yes", str(fake.repo / "data/tmp/nope")], roots=fake) == 2
