#!/usr/bin/env python3
"""Mahabharata Day 1 (episodes 01-03): write the three Kahani plans, validate them with the pipeline's own checks, score the hook options,
and write one ``content_package.json`` per episode (plan + bound source excerpts) ready for ``scripts/kahani_render_cutout.py``.

    PYTHONPATH=src python docs/mahabharata-day1/build_plans.py --sources <dir with m01098.htm..m01101.htm> --out <dir>

Narration is original Hindi retelling of K. M. Ganguli's public-domain English translation (Adi Parva, Sambhava Parva, Sections XCVII-C).
No model call happens here.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from tubeforge.pipeline import kahani_short  # noqa: E402
from tubeforge.providers.content import kahani, virality  # noqa: E402

SERIES = "महाभारत कथा"
BASE = "https://www.ibiblio.org/sripedia/ebooks/mb/m01/"
SOURCE_PAGES = {
    "s1": ("m01098.htm", "Mahabharata, Adi Parva, Sambhava Parva, Section XCVII (K. M. Ganguli translation): Pratipa, Santanu and the maiden by the Ganga"),
    "s2": ("m01099.htm", "Mahabharata, Adi Parva, Sambhava Parva, Section XCVIII (K. M. Ganguli translation): Ganga's condition, the eight children, the eighth child saved"),
    "s3": ("m01100.htm", "Mahabharata, Adi Parva, Sambhava Parva, Section XCIX (K. M. Ganguli translation): the Vasus, Vasishtha's cow Nandini and the curse"),
    "s4": ("m01101.htm", "Mahabharata, Adi Parva, Sambhava Parva, Section C (K. M. Ganguli translation): Devavrata returns to Santanu"),
}
EDITION = ("Mahabharata, Adi Parva, Sambhava Parva, Sections XCVII-C, K. M. Ganguli English translation (1883-96, public domain), "
           "read via the SriPedia mirror at ibiblio.org; the BORI critical edition was not consulted")
TRADITION = "Shantanu's reply and the dialogue are retold in the narrator's words, not verbatim; speeches are traditionally attributed (परंपरा) to the characters"


def character(identifier: str, name: str, rig: str, garment: str, accent: str, skin: str, hair: str, headwear: str, jewellery: str, respectful: bool) -> dict:
    return {"id": identifier, "display_name": name, "rig": rig, "palette": {"garment": garment, "accent": accent, "skin": skin, "hair": hair},
            "headwear": headwear, "jewellery": jewellery, "respectful": respectful}


CAST = {
    "shantanu": character("shantanu", "राजा शंतनु", "king", "#F8F1E0", "#E8861E", "#C68A5A", "#2A1A10", "crown", "royal", False),
    "ganga": character("ganga", "देवी गंगा", "woman", "#F4F8FB", "#9CC4E4", "#C8956A", "#2A1A10", "none", "simple", True),
    "ganga_baby": character("ganga_baby", "देवी गंगा", "woman", "#F4F8FB", "#9CC4E4", "#C8956A", "#2A1A10", "none", "simple", True),
    "devavrata": character("devavrata", "देवव्रत", "man", "#F5EEDA", "#D4A93A", "#C68A5A", "#2A1A10", "none", "simple", False),
    "vasishtha": character("vasishtha", "वशिष्ठ ऋषि", "man", "#E8862A", "#B8651B", "#B58459", "#E8E8E8", "none", "none", True),
    "vasu": character("vasu", "द्यौ वसु", "man", "#F7F0DD", "#E2B84A", "#C68A5A", "#2A1A10", "crown", "royal", True),
    "pratipa": character("pratipa", "प्रतीप", "king", "#F8F1E0", "#E8861E", "#C68A5A", "#E8E8E8", "crown", "royal", False),
}


def scene(template, time, place, cast, narration, highlights, beats=(), props=(), source_ids=("s1",), label=None):
    return {"template": template, "setting": {"time_of_day": time, "place": place},
            "cast": [{"character_id": c, "position": position, "expression": expression, "pose": pose} for c, position, expression, pose in cast],
            "props": list(props), "beats": [{"at_word": word, "action": action, "text": text} for word, action, text in beats],
            "narration": narration, "highlight_words": list(highlights), "place_label": label, "source_ids": list(source_ids)}


def plan(title: str, part: int, ids: list[str], scenes: list[dict], sources_note: list[str]) -> dict:
    return {"title": title, "voice": "hm_omega", "series_name": SERIES, "part": part, "characters": [CAST[i] for i in ids],
            "scenes": scenes, "sources": [EDITION, TRADITION] + sources_note}


FOLLOW = "ऐसी कहानियाँ रोज़ चाहिए तो फॉलो कीजिए।"

# ── hook options per episode: (hook sentence, editorial note). The scorer ranks them; the editor picks. ──
HOOKS = {
    1: ["शंतनु ने गंगा को कौन-सा वचन दिया था?",
        "गंगा ने राजा शंतनु से कौन-सी एक शर्त रखी थी?",
        "एक वचन ने शंतनु से उनका पूरा परिवार छीन लिया, कौन-सा वचन?",
        "क्या आप जानते हैं शंतनु ने गंगा से कौन-सा वचन लिया था?"],
    2: ["गंगा अपने हर नवजात बेटे को नदी में क्यों ले जाती थीं?",
        "गंगा अपने नवजात बच्चों को नदी में क्यों बहा देती थीं?",
        "राजा शंतनु सात बार चुप क्यों रहे?",
        "गंगा के सात पुत्र कहाँ गए?"],
    3: ["आठवें बच्चे को नदी में जाने से किसने रोका?",
        "आठवें बच्चे को किसने बचाया?",
        "शंतनु ने आठवें बच्चे के लिए क्या खोया?",
        "आठवाँ बच्चा कैसे बचा, और गंगा क्यों चली गईं?"],
}


def episodes() -> dict[int, dict]:
    ep1 = plan("शंतनु ने गंगा को कौन-सा वचन दिया?", 1, ["shantanu", "ganga", "pratipa"], [
        scene("hero_entry", "dawn", "road", [("shantanu", "left", "calm", "stand"), ("ganga", "right", "calm", "stand")],
              "{hook} वही वचन आगे चलकर महाभारत की सबसे बड़ी कहानी बन गया।", ["शंतनु", "गंगा", "वचन"],
              beats=[("वचन", "flash", None)], source_ids=["s1", "s2"]),
        scene("journey", "day", "road", [("shantanu", "centre", "calm", "stand")],
              "राजा शंतनु हस्तिनापुर के राजा थे। एक दिन वे शिकार करते हुए गंगा के किनारे जा पहुँचे।", ["शंतनु", "हस्तिनापुर", "गंगा", "किनारे"],
              beats=[("गंगा", "place_label", "गंगा का किनारा")], source_ids=["s1"], label="गंगा का किनारा"),
        scene("court", "dawn", "road", [("shantanu", "left", "calm", "point"), ("ganga", "right", "calm", "stand")],
              "वहाँ उन्होंने एक बहुत सुंदर स्त्री को देखा। शंतनु बोले, तुम जो भी हो, मेरी पत्नी बन जाओ।", ["सुंदर", "स्त्री", "पत्नी"],
              source_ids=["s1"]),
        scene("vigil", "day", "palace", [("pratipa", "left", "calm", "point"), ("shantanu", "right", "calm", "stand")],
              "उनके पिता प्रतीप पहले ही कह चुके थे, उस स्त्री से कभी मत पूछना कि वह कौन है। शंतनु ने पिता की बात मानी।",
              ["प्रतीप", "पूछना", "बात"], beats=[("प्रतीप", "flash", None)], source_ids=["s1"]),
        scene("confrontation", "dawn", "road", [("ganga", "left", "calm", "point"), ("shantanu", "right", "calm", "stand")],
              "गंगा ने शर्त रखी, मैं जो भी करूँ, तुम मुझे कभी रोकोगे नहीं। मुझसे कभी कड़वी बात भी नहीं कहोगे।",
              ["शर्त", "रोकोगे", "कड़वी"], beats=[("शर्त", "flash", None)], source_ids=["s2"]),
        scene("confrontation", "dawn", "road", [("ganga", "left", "calm", "stand"), ("shantanu", "right", "calm", "stand")],
              "लेकिन जिस दिन तुमने रोका, उसी दिन मैं तुम्हें छोड़ दूँगी। शंतनु ने कहा, ऐसा ही होगा।",
              ["लेकिन", "रोका", "छोड़"], source_ids=["s2"]),
        scene("vigil", "day", "road", [("shantanu", "left", "calm", "kneel"), ("ganga", "right", "calm", "stand")],
              "यही था शंतनु का वचन, गंगा को कभी न रोकना। आगे इसी वचन की बड़ी कीमत चुकानी पड़ी।",
              ["शंतनु", "वचन", "गंगा", "कीमत"], beats=[("कीमत", "flash", None)], source_ids=["s1", "s2"]),
        scene("legacy", "day", "road", [("shantanu", "left", "calm", "stand"), ("ganga", "right", "calm", "stand")],
              "आप शंतनु की जगह होते तो क्या यह वचन देते? कमेंट में बताइए। " + FOLLOW,
              ["शंतनु", "वचन", "कमेंट"], source_ids=["s1", "s2"]),
    ], ["Section XCVII: Pratipa's instruction to Santanu; Section XCVIII: Ganga's condition and Santanu's reply 'Be it so'"])

    ep2 = plan("गंगा अपने बच्चों को नदी में क्यों ले गईं?", 2, ["shantanu", "ganga_baby", "vasishtha", "vasu", "ganga"], [
        scene("hero_entry", "night", "road", [("ganga_baby", "left", "calm", "stand"), ("shantanu", "right", "calm", "stand")],
              "{hook} सात बार यही हुआ, और राजा शंतनु चुप रहे।", ["गंगा", "नदी", "चुप"],
              beats=[("चुप", "flash", None)], source_ids=["s2"]),
        scene("court", "day", "palace", [("shantanu", "left", "calm", "stand"), ("ganga_baby", "right", "calm", "stand")],
              "शंतनु और गंगा सुख से रहने लगे। साल बीतते गए, और उनके घर पुत्र का जन्म हुआ।", ["शंतनु", "गंगा", "पुत्र", "जन्म"],
              source_ids=["s2"]),
        scene("journey", "dawn", "road", [("ganga_baby", "centre", "calm", "kneel")],
              "लेकिन बच्चे के जन्म लेते ही गंगा उसे नदी पर ले गईं। उन्होंने कहा, यह तुम्हारे भले के लिए है।", ["लेकिन", "नदी", "भले"],
              beats=[("नदी", "place_label", "गंगा की धारा")], source_ids=["s2"], label="गंगा की धारा"),
        scene("vigil", "night", "palace", [("shantanu", "centre", "grief", "kneel")],
              "शंतनु का मन काँप उठा, पर उन्हें अपना वचन याद था। वे चुप रहे। उन्हें डर था कि गंगा उन्हें छोड़ देंगी।",
              ["शंतनु", "वचन", "चुप", "डर"], source_ids=["s2"]),
        scene("vigil", "night", "hill", [("vasu", "centre", "calm", "stand")],
              "इसका रहस्य गंगा ने खुद बाद में बताया। यह वसुओं के श्राप की पुरानी कथा थी।", ["रहस्य", "वसुओं", "श्राप"],
              beats=[("वसुओं", "place_label", "वसुओं की कथा")], source_ids=["s3"], label="वसुओं की कथा"),
        scene("confrontation", "dawn", "hill", [("vasishtha", "left", "calm", "stand"), ("vasu", "right", "calm", "kneel")],
              "आठ वसु वशिष्ठ ऋषि के आश्रम पहुँचे। उनमें से एक ने ऋषि की गाय नंदिनी चुरा ली।",
              ["वसु", "नंदिनी", "चुरा"], beats=[("नंदिनी", "flash", None)], source_ids=["s3"]),
        scene("confrontation", "night", "hill", [("vasu", "left", "calm", "kneel"), ("ganga", "right", "calm", "stand")],
              "ऋषि ने सबको धरती पर जन्म लेने का श्राप दे दिया। वसुओं ने गंगा से विनती की कि जन्म लेते ही उन्हें मुक्त कर देना।",
              ["श्राप", "वसुओं", "विनती", "मुक्त"], source_ids=["s3"]),
        scene("legacy", "night", "road", [("ganga_baby", "centre", "calm", "stand")],
              "गंगा ने वही किया, इसीलिए वे हर बच्चे को नदी ले गईं। आपको क्या लगता है, आठवाँ बच्चा बचेगा? कमेंट में बताइए। "
              "अगली कड़ी में देखिए। " + FOLLOW,
              ["गंगा", "आठवाँ", "कमेंट"], source_ids=["s2", "s3"]),
    ], ["Section XCVIII: the eight children and Ganga's explanation; Section XCIX: Vasishtha's curse, Nandini the cow, the Vasus' request to Ganga"])

    ep3 = plan("आठवें बच्चे को किसने बचाया?", 3, ["shantanu", "ganga_baby", "ganga", "devavrata", "vasu"], [
        scene("hero_entry", "night", "road", [("ganga_baby", "left", "calm", "stand"), ("shantanu", "right", "calm", "point")],
              "{hook} जवाब है, राजा शंतनु। पर इसकी कीमत बहुत बड़ी थी।", ["आठवें", "बच्चे", "शंतनु"],
              beats=[("शंतनु", "flash", None)], source_ids=["s2"]),
        scene("court", "dawn", "road", [("ganga_baby", "left", "calm", "stand"), ("shantanu", "right", "calm", "point")],
              "आठवें पुत्र के जन्म पर गंगा उसे फिर नदी की ओर ले चलीं। अब शंतनु चुप नहीं रह सके।", ["आठवें", "पुत्र", "नदी", "शंतनु"],
              source_ids=["s2"]),
        scene("confrontation", "night", "road", [("shantanu", "left", "calm", "point"), ("ganga_baby", "right", "calm", "stand")],
              "उन्होंने पुकारा, रुक जाओ! तुम कौन हो? अपने ही बच्चों को नदी में क्यों डाल रही हो?", ["रुक", "कौन", "बच्चों"],
              beats=[("रुक", "flash", None)], source_ids=["s2"]),
        scene("confrontation", "dawn", "road", [("ganga_baby", "left", "calm", "point"), ("shantanu", "right", "calm", "stand")],
              "लेकिन वचन अब टूट चुका था। गंगा बोलीं, मैं जह्नु की पुत्री गंगा हूँ। अब मेरे जाने का समय आ गया है।",
              ["लेकिन", "वचन", "गंगा", "जाने"], source_ids=["s2"]),
        scene("vigil", "night", "hill", [("ganga", "left", "calm", "stand"), ("vasu", "right", "calm", "stand")],
              "उन्होंने बताया कि सात वसु श्राप से मुक्त हो चुके हैं। यह आठवाँ वसु है, जिसे धरती पर लंबा जीवन जीना है।",
              ["सात", "वसु", "आठवाँ", "धरती"], source_ids=["s2", "s3"]),
        scene("journey", "day", "road", [("ganga_baby", "left", "calm", "point"), ("devavrata", "right", "calm", "stand")],
              "गंगा बच्चे को लेकर चली गईं। बरसों बाद वही बालक देवव्रत बनकर पिता के सामने लौटा।",
              ["गंगा", "बच्चे", "देवव्रत", "पिता"], beats=[("देवव्रत", "place_label", "देवव्रत")], source_ids=["s3", "s4"], label="देवव्रत"),
        scene("vigil", "day", "road", [("shantanu", "left", "calm", "stand"), ("devavrata", "right", "calm", "stand")],
              "तो नदी में जाने से आठवें पुत्र को शंतनु ने रोका, अपना वचन तोड़कर। देवव्रत आगे चलकर महाभारत की धुरी बने।",
              ["नदी", "आठवें", "शंतनु", "देवव्रत"], source_ids=["s2", "s4"]),
        scene("legacy", "day", "road", [("shantanu", "left", "calm", "stand"), ("devavrata", "right", "calm", "stand")],
              "आपके हिसाब से शंतनु का फैसला सही था? कमेंट कीजिए। रोज़ एक नई कहानी के लिए फॉलो कीजिए।",
              ["शंतनु", "फैसला", "कमेंट"], source_ids=["s2", "s4"]),
    ], ["Section XCVIII: Santanu's outcry and Ganga's reply; Section XCIX: the child named Gangeya and Devavrata; Section C: the youth shown to Santanu"])
    return {1: ep1, 2: ep2, 3: ep3}


def clean_page(path: Path) -> str:
    text = re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", path.read_text(errors="ignore"))
    text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()
    start, end = text.find("SECTION"), text.find("Next:")
    return text[start:end if end > 0 else None]


def source_records(directory: Path) -> list[dict]:
    records = []
    for source_id, (name, title) in SOURCE_PAGES.items():
        body = clean_page(directory / name)[:6000]
        records.append({"source_id": source_id, "url": BASE + name, "title": title, "excerpt": body, "sha256": hashlib.sha256(body.encode()).hexdigest()})
    return records


def with_hook(raw: dict, hook: str) -> dict:
    copy = json.loads(json.dumps(raw, ensure_ascii=False))
    copy["scenes"][0]["narration"] = copy["scenes"][0]["narration"].replace("{hook}", hook)
    return copy


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sources = source_records(args.sources)
    summary = {}
    for number, raw in episodes().items():
        options = []
        for hook in HOOKS[number]:
            candidate = with_hook(raw, hook)
            first = candidate["scenes"][0]
            first["highlight_words"] = [w for w in first["highlight_words"] if w in kahani.narration_words(first["narration"])] if hasattr(kahani, "narration_words") else first["highlight_words"]
            parsed, problems = kahani.validate_output(candidate, next_part_queued=True)
            score = virality.score_plan(parsed).total if parsed else None
            options.append({"hook": hook, "score": score, "problems": problems})
        chosen = max((o for o in options if o["score"] is not None), key=lambda o: (o["score"], -len(o["hook"])), default=None)
        print(f"\nEP{number:02d} hook options")
        for o in options:
            print(f"  {o['score']}  {o['hook']}   {o['problems'] if o['problems'] else ''}")
        # editorial pick: the first listed hook unless a higher-scoring option is also accurate to the source (see docs)
        hook = HOOKS[number][0] if options[0]["score"] == chosen["score"] else chosen["hook"]
        plan_dict = with_hook(raw, hook)
        parsed, problems = kahani.validate_output(plan_dict, next_part_queued=True)
        report = virality.score_plan(parsed) if parsed else None
        print(f"  CHOSEN: {hook}")
        print(f"  problems: {problems}")
        if parsed:
            print(f"  words {parsed.word_count}  est {parsed.estimated_seconds:.0f}s  virality {report.total}/100  advice {report.advice}")
        summary[number] = {"hook": hook, "options": options, "problems": problems, "virality": report.as_dict() if report else None,
                           "words": parsed.word_count if parsed else None}
        if parsed and not problems:
            folder = args.out / f"ep{number:02d}"
            folder.mkdir(parents=True, exist_ok=True)
            package = kahani_short.build_content_package(parsed, sources)
            (folder / "content_package.json").write_text(json.dumps(package, ensure_ascii=False, indent=1), encoding="utf-8")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "scores.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
