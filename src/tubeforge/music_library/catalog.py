"""Track records, rights tiers, tag derivation and ``suggest``.

Rights tiers (lower is preferred):
  1  free licence we can name (Pixabay Content License, CC0, CC BY with credit)
  2  free download whose terms were not verified (a "royalty free" label on a video is not a licence)
  3  murky: operator-supplied broadcast music (Star Plus Mahabharat). Lowest priority; used when nothing better fits, or when the
     story is about one of its characters (a Krishna story gets Krishna's theme).
Moods and instruments in a record come from the file name / title and the signal analysis; none was heard by a person.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import naming
from .analysis import Features

MOODS = ("calm", "devotional", "joyful", "romantic", "sad", "tense", "epic", "mysterious", "uplifting", "heroic", "playful")
CHARACTERS = ("krishna", "arjuna", "karna", "draupadi", "gandhari", "kunti", "duryodhana", "subhadra", "uttara", "abhimanyu", "ekalavya",
              "vrushali", "sathyavathi", "pandavas", "rukmini", "radha")
FILENAME_CHARACTERS = {"krishna": "krishna", "arjun": "arjuna", "arjuna": "arjuna", "karna": "karna", "draupadi": "draupadi", "darupadi": "draupadi",
                       "yagyaseni": "draupadi", "gandhari": "gandhari", "kunthi": "kunti", "kunti": "kunti", "duryodhan": "duryodhana",
                       "subhadra": "subhadra", "uttara": "uttara", "abhimanyu": "abhimanyu", "ekalavya": "ekalavya", "vrushali": "vrushali",
                       "sathyavathi": "sathyavathi", "pandavas": "pandavas", "rukmini": "rukmini", "radhamma": "radha"}
FILENAME_MOODS = (("tense", ("metal", "rap", "trap")), ("uplifting", ("house", "rock", "heartland")), ("sad", ("sad", "emotional", "grief", "loneliness", "searching")), ("romantic", ("love", "first meet", "romance", "veena")),
                  ("joyful", ("happy", "joyful", "movement")), ("epic", ("war", "battle", "epic", "kurukshetra")),
                  ("devotional", ("govinda", "hare murari", "yada yada", "dharmasya", "devotional", "spiritual", "meditation", "963hz", "963 hz")),
                  ("playful", ("leela",)), ("heroic", ("intro", "entry", "motivational", "motivation")), ("calm", ("ambient", "relaxing", "calm", "zen", "classical")),
                  ("uplifting", ("motivational", "motivation", "inspir")))
FILENAME_INSTRUMENTS = (("flute", ("flute", "bansuri")), ("humming", ("humming", "aa aa aa")), ("piano", ("piano",)), ("veena", ("veena",)),
                        ("sitar", ("sitar",)), ("tanpura", ("tanpura", "drone")), ("orchestral", ("orchestral", "epic motivation")), ("percussion", ("drums", "trap", "rap", "metal", "rock")))
FILENAME_GENRES = (("electronic", ("house", "trap", "edm", "electronic")), ("rock", ("rock",)), ("metal", ("metal",)), ("hiphop", ("rap", "trap")),
                   ("ambient", ("ambient", "relaxing", "meditation", "963hz")), ("indian-classical", ("indian instrumental classical", "raga", "indian classical", "bansuri", "tanpura")),
                   ("cinematic", ("epic", "motivation", "orchestral")), ("film-score", ("bgm", "mahabharat")))
HIGH_WORDS = ("war", "battle", "epic", "kurukshetra", "metal", "rap", "trap", "house", "rock", "motivat", "happy", "joyful", "movement", "dance")
LOW_WORDS = ("sad", "emotional", "grief", "loneliness", "ambient", "relaxing", "meditat", "963hz", "piano", "humming", "love", "veena", "calm", "bansuri", "touch", "searching")
MEDIUM_WORDS = ("intro", "entry", "theme", "leela", "classical", "devotional", "govinda", "yada")
SFX_HINTS = ("sound effect", "loop sound", "trap drums")
TIER_PENALTY = {1: 0, 2: 6, 3: 40}


@dataclass
class Track:
    id: str
    file: str                       # relative to the library root
    original_name: str
    title: str
    source: str                     # starplus | pixabay | yellowtunes | ashamaluev | misc
    tier: int
    rights_note: str
    kind: str                       # music | sfx
    duration: float
    sha256: str
    moods: list[str] = field(default_factory=list)
    characters: list[str] = field(default_factory=list)
    instruments: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)
    energy: str = "medium"
    tempo_bpm: float = 0.0
    key: str = ""
    mode: str = ""
    texture: str = ""
    arc: str = ""
    brightness: str = ""
    use: list[str] = field(default_factory=list)      # intro | bed | climax | outro | loop
    source_url: str = ""
    attribution_required: bool = False
    attribution: str = ""
    tags_basis: str = "file name + signal analysis; not heard by a person"
    features: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def _contains(text: str, words) -> bool:
    return any(w in text for w in words)


def hints_from_name(name: str) -> dict:
    text = re.sub(r"[_\-]+", " ", name.lower())
    characters = sorted({v for k, v in FILENAME_CHARACTERS.items() if re.search(rf"\b{k}\b", text)})
    moods = [m for m, words in FILENAME_MOODS if _contains(text, words)]
    instruments = [i for i, words in FILENAME_INSTRUMENTS if _contains(text, words)]
    scene = [s for s, words in (("intro", ("intro", "entry")), ("theme", ("theme",))) if _contains(text, words)]
    genres = [g for g, words in FILENAME_GENRES if _contains(text, words)]
    return {"characters": characters, "moods": moods, "instruments": instruments, "genres": genres, "scene": scene, "sfx": _contains(text, SFX_HINTS)}


def source_of(name: str) -> tuple[str, int, str, bool]:
    """(source, rights tier, note, attribution advisable) from the file name alone; operator catalogs refine it."""
    low = name.lower()
    if low.startswith("poorartistt-"):
        return "pixabay", 1, "Pixabay Content License (PoorArtistt)", False
    if "yellow tunes" in low:
        return "yellowtunes", 2, "downloaded 'royalty free' video; licence terms not verified", False
    if "ashamaluev" in low:
        return "ashamaluev", 2, "AShamaluev free-with-credit track; credit the artist, terms not verified", True
    return "misc", 2, "supplied file; licence terms not verified", False


def derive(features: Features, hints: dict) -> tuple[list[str], str, list[str]]:
    moods = list(hints["moods"])
    f = features
    if not moods:
        if f.texture == "ambient":
            moods = ["calm", "mysterious"] if f.brightness == "dark" else ["calm"]
        elif f.mode == "minor" and (f.tempo_bpm == 0 or f.tempo_bpm < 95):
            moods = ["sad"]
        elif f.mode == "minor":
            moods = ["tense", "epic"]
        elif f.tempo_bpm >= 100:
            moods = ["joyful", "uplifting"]
        else:
            moods = ["calm", "uplifting"]
    energy = "medium"                                   # assigned library-wide by assign_energy(): loud mastering makes absolute thresholds useless
    use = []
    if hints["scene"] or f.fade_in:
        use.append("intro")
    if f.texture in ("ambient", "sparse") or f.arc == "steady":
        use.append("bed")
    if f.arc == "builds":
        use.append("climax")
    if f.fade_out:
        use.append("outro")
    if f.duration >= 90 and not f.fade_in and not f.fade_out:
        use.append("loop")
    return [m for m in dict.fromkeys(moods) if m in MOODS], energy, use or ["bed"]


def suggest(tracks: list[Track], *, moods=(), character: str | None = None, energy: str | None = None, instruments=(), seconds: float | None = None,
            kind: str = "music", limit: int = 5, allow_murky: bool = True) -> list[dict]:
    """Rank tracks for a story. Character themes win when the story is about that character; otherwise free tiers come first and a
    murky (tier 3) track is chosen only when it matches the mood clearly better than anything free does."""
    out = []
    for t in tracks:
        if t.kind != kind or (t.tier == 3 and not allow_murky):
            continue
        reasons, score = [], 0.0
        if character and character in t.characters:
            score += 100
            reasons.append(f"theme of {character}")
        elif character and t.tier == 3 and t.characters and character not in t.characters:
            score -= 15                                              # another character's theme
        hits = [m for m in moods if m in t.moods]
        score += 30 * len(hits)
        if hits:
            reasons.append("mood " + "+".join(hits))
        if energy and t.energy == energy:
            score += 10
            reasons.append(f"{energy} energy")
        inst = [i for i in instruments if i in t.instruments]
        score += 6 * len(inst)
        if inst:
            reasons.append("with " + "+".join(inst))
        if seconds:
            if t.duration >= seconds:
                score += 8
                reasons.append("long enough")
            elif t.duration < seconds * 0.5 and "loop" not in t.use:
                score -= 12
                reasons.append("short, would loop")
        if "bed" in t.use:
            score += 2
        score -= TIER_PENALTY[t.tier]
        if t.tier == 3 and not character:
            reasons.append("murky rights tier: only because nothing free fits better")
        out.append({"id": t.id, "file": t.file, "score": round(score, 1), "tier": t.tier, "moods": t.moods, "energy": t.energy, "duration": round(t.duration, 1), "why": reasons})
    out.sort(key=lambda r: (-r["score"], r["tier"], r["id"]))
    return out[:limit]


def save(path: Path, tracks: list[Track], *, root: str, duplicates: list[dict] | None = None) -> None:
    path.write_text(json.dumps({"schema_version": 1, "root": root, "duplicates": duplicates or [], "tracks": [t.as_dict() for t in tracks]}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def load(path: Path) -> list[Track]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Track(**row) for row in data["tracks"]]


STORY_MOODS = {"sad": ("sad", "grief", "tragic", "loss", "mourn", "death", "alone", "lonel", "cry"), "romantic": ("love", "romance", "romantic", "wedding"),
               "joyful": ("joy", "celebrat", "happy", "festival", "victory"), "epic": ("war", "battle", "epic", "kurukshetra", "empire", "cosmos", "universe"),
               "devotional": ("devotion", "prayer", "bhakti", "dharma", "sanatan", "spiritual", "god", "temple", "veda", "gita"),
               "calm": ("calm", "peace", "meditat", "nature", "river", "himalaya", "gurukul", "dawn", "sunrise"), "mysterious": ("mystery", "unknown", "origin", "beginning", "cosmos", "ancient"),
               "heroic": ("hero", "brave", "warrior", "courage"), "playful": ("playful", "mischief", "child", "leela")}


def infer_query(story: str) -> dict:
    """Moods and a character from a story brief, by keyword. The caller can always override either."""
    text = story.lower()
    characters = [v for k, v in FILENAME_CHARACTERS.items() if re.search(rf"\b{k}\b", text)]
    moods = [m for m, words in STORY_MOODS.items() if any(w in text for w in words)]
    return {"character": characters[0] if characters else None, "moods": moods}


def standard_filename(t: Track) -> str:
    subject = naming.slug(t.title)
    mood = "sfx" if t.kind == "sfx" else (t.moods[0] if t.moods else "calm")
    suffix = Path(t.file).suffix
    return naming.standard_name(source=t.source, subject=subject, mood=mood, energy=t.energy, bpm=t.tempo_bpm, seconds=t.duration, sha256=t.sha256, suffix=suffix)


def assign_energy(tracks: list[Track]) -> None:
    """Energy relative to this library: the average rank of busyness (onsets/s), movement, level and brightness, cut into thirds."""
    music = [t for t in tracks if t.kind == "music" and t.features]
    if len(music) < 3:
        return
    keys = ("onsets_per_second", "flux_ratio", "loudness_db", "centroid_hz")
    score = {t.id: 0.0 for t in music}
    def prior(t: Track) -> str | None:
        words = t.original_name.lower().replace("_", " ")
        for level, group in (("high", HIGH_WORDS), ("low", LOW_WORDS), ("medium", MEDIUM_WORDS)):   # the first group with a hit decides
            if any(w in words for w in group):
                return level
        return None

    for key in keys:
        for rank, t in enumerate(sorted(music, key=lambda t: t.features[key])):
            score[t.id] += rank / (len(music) - 1)
    order = sorted(music, key=lambda t: score[t.id])
    third = len(order) / 3
    for position, t in enumerate(order):
        t.energy = prior(t) or ("low" if position < third else "medium" if position < 2 * third else "high")
        if t.energy == "high" and "climax" not in t.use:
            t.use.append("climax")
        if "calm" in t.moods and t.energy == "high" and "ambient" not in t.genres and len(t.moods) > 1:
            t.moods.remove("calm")
    for t in tracks:
        if t.kind == "sfx":
            t.moods = []
            t.energy = "high" if t.features.get("onsets_per_second", 0) > 2.5 else "medium"
