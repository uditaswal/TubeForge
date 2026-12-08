"""Structural security scan of an asset archive, without extracting anything.

Usage: python -I scripts/assets/scan_zip.py ZIP REPORT.json

Checks every entry for: path traversal or absolute paths, symlinks, encryption, suspicious compression ratio
(zip bomb), executable/script/macro file types, nested archives, and declared size vs disk space.
Then it reads the first bytes of each risky-looking entry and compares the real type with the extension.
Nothing is written except the report. A virus scan (ClamAV) runs separately on the extracted files.
"""
from __future__ import annotations

import json
import shutil
import stat
import sys
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

EXECUTABLE = {".exe", ".dll", ".com", ".scr", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".hta",
              ".lnk", ".jar", ".apk", ".sh", ".py", ".pl", ".php", ".rb", ".app", ".dmg", ".pkg", ".deb", ".rpm", ".elf",
              ".so", ".dylib", ".sys", ".cpl", ".reg", ".iso", ".img"}
MACRO = {".docm", ".xlsm", ".pptm", ".dotm", ".xltm"}
ACTIVE = {".html", ".htm", ".svg", ".pdf", ".swf", ".xml"}          # can carry scripts; not blocked, but noted
ARCHIVE = {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz"}
MEDIA = {".wav", ".mp3", ".aif", ".aiff", ".flac", ".ogg", ".m4a", ".mp4", ".mov", ".mkv", ".webm", ".avi", ".png", ".jpg",
         ".jpeg", ".gif", ".webp", ".psd", ".ai", ".eps", ".tif", ".tiff", ".ttf", ".otf", ".json", ".txt", ".md", ".prproj",
         ".aep", ".mogrt", ".cube", ".lut", ".srt", ".ffx", ".prfpset", ".bmp", ".heic", ".exr", ".dng", ".raw", ".cr2"}
MAGIC = [(b"MZ", "windows-executable"), (b"\x7fELF", "elf-executable"), (b"\xcf\xfa\xed\xfe", "macho"), (b"\xca\xfe\xba\xbe", "macho/java"),
         (b"PK\x03\x04", "zip"), (b"Rar!", "rar"), (b"7z\xbc\xaf", "7z"), (b"#!", "script"), (b"%PDF", "pdf"),
         (b"RIFF", "riff(wav/avi/webp)"), (b"ID3", "mp3"), (b"\xff\xfb", "mp3"), (b"\xff\xf3", "mp3"), (b"\xff\xf2", "mp3"),
         (b"\x89PNG", "png"), (b"\xff\xd8\xff", "jpeg"), (b"GIF8", "gif"), (b"fLaC", "flac"), (b"OggS", "ogg"), (b"FORM", "aiff"),
         (b"8BPS", "psd")]


def magic(head: bytes) -> str:
    for sig, name in MAGIC:
        if head.startswith(sig):
            return name
    if head[4:8] == b"ftyp":
        return "mp4/mov"
    if head[:4] == b"\x1aE\xdf\xa3":
        return "mkv/webm"
    return "unknown"


def unsafe_path(name: str) -> str | None:
    if name.startswith(("/", "\\")) or (len(name) > 1 and name[1] == ":"):
        return "absolute path"
    parts = PurePosixPath(name.replace("\\", "/")).parts
    if ".." in parts:
        return "path traversal (..)"
    if any(ord(c) < 32 for c in name):
        return "control character in name"
    return None


def scan(zip_path: Path) -> dict:
    flags, kinds, folders, total, entries = [], Counter(), Counter(), 0, 0
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            entries += 1
            name = info.filename
            if name.endswith("/"):
                continue
            total += info.file_size
            top = PurePosixPath(name).parts[0] if PurePosixPath(name).parts else ""
            folders[top] += 1
            ext = PurePosixPath(name).suffix.lower()
            kinds[ext or "(none)"] += 1
            reasons = []
            why = unsafe_path(name)
            if why:
                reasons.append(why)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                reasons.append("symlink")
            if info.flag_bits & 0x1:
                reasons.append("encrypted")
            if info.compress_size and info.file_size / info.compress_size > 200 and info.file_size > 50_000_000:
                reasons.append(f"compression ratio {info.file_size / info.compress_size:.0f}:1 (possible zip bomb)")
            if ext in EXECUTABLE:
                reasons.append(f"executable/script type {ext}")
            if ext in MACRO:
                reasons.append(f"macro document {ext}")
            if ext in ARCHIVE:
                reasons.append(f"nested archive {ext}")
            if mode & 0o111 and not stat.S_ISDIR(mode):
                reasons.append("executable bit set")
            real = None
            if ext not in MEDIA or reasons:
                with z.open(info) as f:
                    real = magic(f.read(16))
                if real in ("windows-executable", "elf-executable", "macho", "macho/java", "script") and "executable" not in " ".join(reasons):
                    reasons.append(f"content is {real} despite extension {ext or '(none)'}")
            elif info.file_size:
                with z.open(info) as f:
                    real = magic(f.read(16))
                if real in ("windows-executable", "elf-executable", "macho", "script"):
                    reasons.append(f"content is {real} despite media extension {ext}")
            if reasons:
                flags.append({"path": name, "size": info.file_size, "real_type": real, "reasons": reasons})
            elif ext in ACTIVE:
                kinds["(active content noted: " + ext + ")"] += 0
    free = shutil.disk_usage(zip_path.parent).free
    return {"zip": str(zip_path), "zip_bytes": zip_path.stat().st_size, "entries": entries, "uncompressed_bytes": total,
            "disk_free_bytes": free, "fits_on_disk": total * 1.1 < free, "top_folders": dict(folders.most_common()),
            "extensions": dict(kinds.most_common()), "flagged": flags, "flagged_count": len(flags)}


def main() -> int:
    report = scan(Path(sys.argv[1]))
    Path(sys.argv[2]).write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("entries", "uncompressed_bytes", "fits_on_disk", "flagged_count", "top_folders")}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
