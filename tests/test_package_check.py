import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("package_check", Path(__file__).resolve().parents[1] / "scripts/package_check.py")
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)


def write(tmp_path, name, text="x"):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def files(tmp_path, **over):
    base = {"final": write(tmp_path, "f.mp4"), "thumbnail": write(tmp_path, "t.png"),
            "description": write(tmp_path, "d.txt", "Synthetic narration: Google TTS."), "tags": write(tmp_path, "g.txt", "a, b"),
            "captions": write(tmp_path, "c.srt", "1\n0 --> 1\na\n\n2\n1 --> 2\nb\n\n3\n2 --> 3\nc\n"),
            "chapters": write(tmp_path, "ch.txt", "0:00 Intro\n1:00 Two\n2:00 Three\n"), "credits": write(tmp_path, "cr.txt")}
    base.update(over)
    return base


def statuses(result):
    return {(s, n) for s, n, _ in result}


def test_complete_long_package_passes(tmp_path):
    assert not any(s == "FAIL" for s, _, _ in pc.check(files(tmp_path), tmp_path))


def test_missing_captions_fails(tmp_path):
    arts = files(tmp_path)
    del arts["captions"]
    assert ("FAIL", "captions") in statuses(pc.check(arts, tmp_path))


def test_short_does_not_need_chapters_or_tags_but_needs_captions(tmp_path):
    arts = files(tmp_path)
    for k in ("chapters", "tags", "credits"):
        del arts[k]
    assert not any(s == "FAIL" for s, _, _ in pc.check(arts, tmp_path, short=True))
    del arts["captions"]
    assert ("FAIL", "captions") in statuses(pc.check(arts, tmp_path, short=True))


def test_chapter_and_tag_rules_and_disclosure_warning(tmp_path):
    arts = files(tmp_path, chapters=write(tmp_path, "ch2.txt", "0:30 Late\n1:00 B\n2:00 C\n"), tags=write(tmp_path, "g2.txt", "t" * 501),
                 description=write(tmp_path, "d2.txt", "Plain text."))
    got = statuses(pc.check(arts, tmp_path))
    assert ("FAIL", "chapters") in got and ("FAIL", "tags") in got and ("WARN", "description") in got
