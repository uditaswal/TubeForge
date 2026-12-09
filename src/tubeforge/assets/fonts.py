"""Font registry for the operator's pack (docs/assets-library.md, task T5): only families whose licence is open (OFL / Apache, as published by Google Fonts),
picked per story arc so thumbnails and titles do not all use one face. Files stay in the library (they are not copied into the repository, so nothing is redistributed).

The pack carries no licence files: the OFL/Apache status below comes from the family names (Google Fonts releases), so credit them as operator-supplied and verify
before a commercial upload. Legacy non-Unicode Hindi fonts (Kruti Dev, Chanakya) are refused by ``assets.rights``.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from tubeforge.assets import rights

HINDI = "new one/Fonts/Fonts - 900MB - FREE/Hindi Fonts/"
# family -> (devanagari, licence, {weight: file under the library})
FAMILIES: dict[str, tuple[bool, str, dict[str, str]]] = {
    "Yatra One": (True, "OFL", {"regular": HINDI + "YatraOne-Regular.ttf"}),
    "Kadwa": (True, "OFL", {"regular": HINDI + "Kadwa-Regular.ttf", "bold": HINDI + "Kadwa-Bold.ttf"}),
    "Sura": (True, "OFL", {"regular": HINDI + "Sura-Regular.ttf", "bold": HINDI + "Sura-Bold.ttf"}),
    "Mukta": (True, "OFL", {"bold": HINDI + "Mukta-Bold.ttf", "extrabold": HINDI + "Mukta-ExtraBold.ttf"}),
    "Palanquin Dark": (True, "OFL", {"medium": HINDI + "PalanquinDark-Medium.ttf", "bold": HINDI + "PalanquinDark-Bold.ttf"}),
    "Sumana": (True, "OFL", {"regular": HINDI + "Sumana-Regular.ttf", "bold": HINDI + "Sumana-Bold.ttf"}),
    "Kurale": (True, "OFL", {"regular": HINDI + "Kurale-Regular.ttf"}),
    "Barlow": (False, "OFL", {"black": "new one/Fonts/Fonts - 900MB - FREE/barlow/Barlow-Black.otf"}),
}


def families(devanagari: bool | None = None) -> list[str]:
    return [name for name, (dev, _, _) in FAMILIES.items() if devanagari is None or dev == devanagari]


def pick_family(arc: str, *, devanagari: bool = True, exclude: tuple[str, ...] = ()) -> str:
    """A stable family for ``arc`` (same arc, same face), different arcs spread over the registry; ``exclude`` skips faces used by the previous video."""
    pool = [f for f in families(devanagari) if f not in exclude] or families(devanagari)
    return pool[int(hashlib.sha256(arc.encode()).hexdigest(), 16) % len(pool)]


def font_file(family: str, weight: str, library: Path) -> Path:
    _, _, files = FAMILIES[family]
    rel = files.get(weight) or next(iter(files.values()))
    rights.assert_usable(rel)
    path = Path(library) / rel
    if not path.is_file():
        raise FileNotFoundError(path)
    return path


def font_face_css(family: str, weight: str, library: Path) -> str:
    """``@font-face`` rule for a Chromium page (file URL), so a renderer can load the pack's font without copying it."""
    return f"@font-face{{font-family:'{family}';src:url('{font_file(family, weight, library).resolve().as_uri()}')}}"
