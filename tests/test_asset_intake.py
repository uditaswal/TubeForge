import json
import stat
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _zip(path: Path) -> None:
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("Pack/SFX/whoosh_fast.wav", b"RIFF" + b"\0" * 60)
        z.writestr("Pack/Memes/bruh.mp3", b"ID3" + b"\0" * 20)
        z.writestr("Pack/tools/setup.exe", b"MZ" + b"\0" * 20)
        z.writestr("Pack/SFX/riser.wav", b"MZ" + b"\0" * 20)                 # executable disguised as audio
        z.writestr("../../escape.txt", b"nope")
        link = zipfile.ZipInfo("Pack/link")
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        z.writestr(link, "/etc/passwd")


def _run(*args):
    return subprocess.run([sys.executable, "-I", *map(str, args)], capture_output=True, text=True, check=True).stdout


def test_scan_flags_traversal_executables_disguises_and_symlinks(tmp_path):
    archive, report = tmp_path / "a.zip", tmp_path / "r.json"
    _zip(archive)
    _run(ROOT / "scripts/assets/scan_zip.py", archive, report)
    data = json.loads(report.read_text())
    reasons = {f["path"]: " ".join(f["reasons"]) for f in data["flagged"]}
    assert "path traversal" in reasons["../../escape.txt"]
    assert "executable" in reasons["Pack/tools/setup.exe"]
    assert "despite media extension" in reasons["Pack/SFX/riser.wav"]
    assert "symlink" in reasons["Pack/link"]
    assert "Pack/SFX/whoosh_fast.wav" not in reasons


def test_extract_quarantines_flagged_skips_memes_and_stays_inside(tmp_path):
    archive, report, dest = tmp_path / "a.zip", tmp_path / "r.json", tmp_path / "lib"
    _zip(archive)
    _run(ROOT / "scripts/assets/scan_zip.py", archive, report)
    counts = json.loads(_run(ROOT / "scripts/assets/extract_assets.py", archive, report, dest, "--skip", "memes").strip())
    assert (dest / "Pack/SFX/whoosh_fast.wav").exists()
    assert not (dest / "Pack/Memes").exists() and counts["skipped_folder"] == 1
    q = dest / "_quarantine/Pack/tools/setup.exe"
    assert q.exists() and oct(q.stat().st_mode & 0o777) == "0o600"
    assert (dest / "_quarantine/Pack/SFX/riser.wav").exists() and not (dest / "Pack/SFX/riser.wav").exists()
    assert not (tmp_path / "escape.txt").exists() and counts["rejected_name"] == 1
    assert not any(p.is_symlink() for p in dest.rglob("*"))
    # a rerun resumes without rewriting
    again = json.loads(_run(ROOT / "scripts/assets/extract_assets.py", archive, report, dest, "--skip", "memes").strip())
    assert again["extracted"] == 0 and again["unchanged"] >= 1


def test_index_records_tags_and_skips_quarantine(tmp_path):
    archive, report, dest = tmp_path / "a.zip", tmp_path / "r.json", tmp_path / "lib"
    _zip(archive)
    _run(ROOT / "scripts/assets/scan_zip.py", archive, report)
    _run(ROOT / "scripts/assets/extract_assets.py", archive, report, dest, "--skip", "memes")
    subprocess.run([sys.executable, str(ROOT / "scripts/assets/index_assets.py"), str(dest)], check=True, capture_output=True)
    files = json.loads((dest / "index.json").read_text())["files"]
    paths = [f["path"] for f in files]
    assert "Pack/SFX/whoosh_fast.wav" in paths and not any("_quarantine" in p for p in paths)
    rec = next(f for f in files if f["path"].endswith("whoosh_fast.wav"))
    assert rec["kind"] == "audio" and "whoosh" in rec["tags"] and "fast" in rec["tags"]
    assert (dest / "INDEX.md").exists()


def test_sniff_tree_quarantines_disguised_and_executable_files(tmp_path):
    lib = tmp_path / "lib"
    (lib / "Pack/SFX").mkdir(parents=True)
    (lib / "Pack/SFX/ok.wav").write_bytes(b"RIFF0000WAVE")
    (lib / "Pack/SFX/fake.mp3").write_bytes(b"\x7fELF" + b"\0" * 12)
    (lib / "Pack/run.bat").write_bytes(b"echo hi")
    (lib / "Pack/SFX/ok.wav").chmod(0o755)
    _run(ROOT / "scripts/assets/sniff_tree.py", lib, tmp_path / "s.json")
    assert (lib / "_quarantine/Pack/SFX/fake.mp3").exists() and (lib / "_quarantine/Pack/run.bat").exists()
    assert (lib / "Pack/SFX/ok.wav").stat().st_mode & 0o111 == 0
