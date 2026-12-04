# Gen-Z Hinglish for Hindu dharma Shorts

Use Roman Hinglish that sounds like speech. Keep Hindi as the sentence spine
and reach for English when the audience would naturally use it. “Result ka
stress prep ka time kha raha hai” is easier to say than a formal translation
of “anxiety about outcomes.” Give viewers an immediate gloss for essential
terms such as *phal* (result). Let names, scripture titles, and key terms retain
their meaning and spelling.

## Lexicon

One slang beat per scene is a ceiling. Read the whole script aloud. Keep the
plain wording whenever the slang needs its own explanation.

| Term | Where it fits | Example |
| --- | --- | --- |
| rizz | Charm in a low-stakes human situation | “Pitch mein rizz tha, ab dekhte hain promise kaun nibhata hai.” |
| no cap | Brief emphasis about a relatable experience | “Result se pehle refresh button thak gaya, no cap.” |
| simp | A distinctly playful narrator aside about a mortal's infatuation. It can sound contemptuous, so favour a gentler line for mixed audiences. | “Ganga ko ek baar dekh ke Shantanu simp ban gaye.” The jab is at Shantanu. Use “Shantanu pehli nazar mein hi Ganga par fida ho gaye” if the scene needs warmth. |
| aura | Composure or presence that the scene actually shows | “Sab chillaa rahe the. Uska calm hi alag aura de raha tha.” |
| plot twist | A real turn in the story or a misread line | “Plot twist yeh hai ki shlok ka aakhri hissa kaam chhodne par bhi baat karta hai.” |
| locked in | A concrete shift into focus | “Phone side mein gaya aur woh prep mein locked in ho gayi.” |
| low-key | Understated observation about an ordinary choice | “Apni galti group chat mein maanna low-key tough hai.” |
| main character energy | Light teasing about a human taking the spotlight | “Credit ka time aaya aur uski main character energy on ho gayi.” |
| red flag | An observable behaviour with a clear downside | “Apni mistake dost par daalna red flag hai.” |
| clutch | A timely action with a demonstrated consequence | “Usne last minute data recover kiya. Clutch.” |
| side quest | A clearly optional distraction | “Notes banana tha, par stationery shopping side quest ban gayi.” |
| refresh loop | A repeated, visible action viewers recognise | “Marks ka page khol ke tum refresh loop mein phas gaye.” |

Playfulness can land on a mortal character's decision, a story turn, or the
narrator's own analogy. Keep deities, scripture, sacred practices, and devotees
outside the punchline. Skip slang when it would reduce grief, humiliation,
devotion, or a serious ethical dilemma to a joke. Review the words together
with the proposed caption and image.

Check the episode and details against the supplied source. Name a retelling or
adaptation when that is the evidence. Mark modern applications as examples
(“Maan lo…”). Keep paraphrases out of quotation marks and attribute
interpretations when the line depends on one. Never fabricate dialogue,
motives, verse numbers, results, or source coverage. The Shantanu line above
demonstrates tone only and requires episode evidence before production use.

## Reference-reel review

When reviewed observations are available in [reference-reels.md](reference-reels.md),
bring the reel IDs and timestamps into the voice review. Compare opening
phrase length, time to the first concrete detail, Hindi-to-English switches,
time to the payoff, and ending type. Use repeated, inspectable patterns to
revise the hook and pacing guidance below. The episode's factual evidence
comes from its own source packet. Treat retention and virality as unmeasured
unless the corresponding analytics are available. Reference-reel analysis
was unavailable for this draft.

## Companion skill files

The worktree mounts `.agents/` read-only. The blocks below are complete file
contents for the indicated destinations. The sample uses the canonical v7
portrait contract. This guide is the lexicon and reference-reel review
resource for the companion skill.

### `.agents/skills/hinglish-viral-script/SKILL.md`

````markdown
---
name: hinglish-viral-script
description: >-
  Editorial guidance for youth-facing Roman Hinglish Hindu dharma Shorts.
  Use with canonical yt-script to sharpen hooks, choose respectful Gen-Z slang,
  pace narration, and land the payoff.
---

# Hinglish dharma Shorts

Use [yt-script](../yt-script/SKILL.md) for production narration, hook scoring,
and scene output. Apply this guidance during drafting and editorial review.
Read the [Hinglish style guide](../../../docs/viral-hinglish-style.md) for the
lexicon, respect rules, source checks, and the worked Mahabharata example.

## Hook rubric

Draft five choices against yt-script's formulas and run its scorer. Score each
row from 0 (absent) to 1 (partial) to 2 (clear). Aim for at least 7/8 with no
zero. An unsupported or disrespectful line fails regardless of score. Read
the choices aloud and use the scores as editorial signals.

| Check | What earns two points |
| --- | --- |
| Curiosity gap | The opening leaves one clear choice, consequence, or contradiction unresolved. The short closes it. |
| Stakes | The line establishes what could be lost, what gets harder, or what decision changes. |
| Specificity | The viewer hears a named scene, verse, decision, object, or everyday dilemma. |
| Bold claim | A defensible, surprising assertion leads the sentence. The evidence and payoff carry its exact wording. |

Ban generic openers such as “Kya aap jaante hain…”, “Kya tumhe pata hai…”,
and “Did you know…”. Skip greetings and programme introductions. A specific
question can work when the choice and its immediate cost are already clear.

```bash
python3 .agents/skills/hinglish-viral-script/hook_lint.py 'Marks ka stress tumhari prep kha raha hai, aur Gita ka ek shlok raasta dikhata hai.'
```

## Hook rewrites

The modern scenarios are illustrative. For Gita examples, check the
[verse and published translation](https://vedabase.io/en/library/bg/2/47/).
Build a payoff that answers the exact hook you choose.

| Setup | Weak hook | Stronger hook |
| --- | --- | --- |
| Gita and action | Kya aap jaante hain karma kya hai? | Gita ka ek shlok result ki tension mein chhuti hui prep par bhi fit baithta hai. |
| Gita and inaction | Aaj hum karma ki baat karenge. | Result pakka nahi hai, phir bhi Gita ka ek shlok kaam se bhaagne ka excuse kaat deta hai. |
| Gita and entitlement | Kya tumhe pata hai phal kya hai? | Gita mein kaam par haq hai, par us line ka doosra hissa result ki guarantee hata deta hai. |
| Gita and a shortcut | Is verse ka secret jaan lo. | Gita ki karma wali line ko shortcut samjha, toh uska aakhri hissa miss ho gaya. |
| Gita and motive | Gita mein bahut wisdom hai. | Gita ka ek shlok tumhari mehnat aur tumhari mehnat ka reason alag karke dikhata hai. |
| Gita and the exam | Students ko Gita padhni chahiye. | Marks ka stress tumhari prep kha raha hai, aur Gita ka ek shlok raasta dikhata hai. |
| Gita and an audition | Kabhi audition diya hai? | Callback tumhare haath mein nahi, par Gita ki karma wali line rehearsal par fit baithti hai. |
| Gita and a rejected draft | Failure ke baare mein baat karte hain. | Draft reject hua, aur ab draft kholna bhi mushkil hai. Gita ka ek shlok yahin kaam aata hai. |
| Duty and a group project | Duty bahut important hoti hai. | Group project mein credit sabko milna hai, par deadline tak tumhare hisse ka kaam ek hi hai. |
| Duty without applause | Achhe kaam karne chahiye. | Sab group photo ke liye ruk gaye, par asli duty toh chairs wapas rakhne se shuru hui. |
| An honest score | Sach bolna good habit hai. | Scorecard ki galti se tum jeet gaye, aur sach bolte hi trophy haath se jaayegi. |
| An honest apology | Kya aapko sorry bolna aata hai? | Sorry ke baad ek chhota sa “but” aaya, aur poori apology phir se argument ban gayi. |
| Restraint | Gussa karna buri baat hai. | Ek screenshot group chat mein bhejo aur tum jeet jaoge, par dost ka trust bhi wahi khatam hoga. |
| Restraint in a crowd | Kabhi pressure feel kiya hai? | Puri row hans rahi thi, aur tumhari ek hansi us joke ko permission de deti. |
| Keeping a promise | Promises ki value samjho. | Final ka invite aaya usi raat jab tumne dost ki shift cover karne ka promise kiya. |
| Conflicting duties | Dharma ka matlab kya hai? | Ek hi ghante mein do promises aa gaye, aur dono log tum par depend kar rahe hain. |
| Service | Seva karna kyun zaroori hai? | Bhandare mein camera band hua, par seva ki baari bartan dhone tak chalti hai. |
| Sharing credit | Teamwork is important. | Presentation tumne di, par credit dete waqt us dost ka naam chhoot gaya jisne data bachaya. |
| Correcting a rumour | Misinformation ke baare mein suno. | Galat forward das logon tak gaya, aur correction bhejne ka awkward kaam ab tumhara hai. |
| Generosity | Help karni chahiye. | Tumhari extra notebook se dost ka test bach sakta hai, par usne abhi tak maanga bhi nahi. |
| Compassion | Dayalu banna chahiye. | New kid ka lunch tray gir gaya, aur tumhari table par ek seat abhi bhi khaali hai. |
| Fairness | Fair rehna kyun important hai? | Team trials mein last spot bacha hai, aur sabse weak score tumhare best friend ka hai. |
| An unfair shortcut | Cheating galat hai. | Exam link group chat mein aa gaya, aur ab honest score choose karna pehle se mushkil hai. |
| A quiet choice | Aaj ka dharma lesson suno. | Raste mein wallet mila, aur paise uthane se pehle ID par ek naam dikh gaya. |

## Pace and close

- Put the conflict in the first breath and first frame. Aim for 8–14 words.
  Respect the active profile's cap, including 18 words for a legacy hook.
- For a 30–55 second legacy Short, start around 75–135 words at 150 words/minute
  and fit the application's duration-specific bounds. Give each of the six
  scenes one job. Move through the hook, concrete dilemma, teaching, turn,
  modern application, and close. Break at a natural breath, usually around
  8–15 words. Read the transitions out loud.
- Make each visual advance the idea. Keep display copy short except where the
  schema requires exact spoken text. Keep narration, claim IDs, storyboard
  directions, and reveal anchors in their designated fields.
- Resolve the hook before one audience ask. **Apply** with “Aaj ka next step
  likho.” **Reflect** with a pointed question about the choice. **Save** with
  “Stress aaye toh isse replay karna.” For a loop profile, finish with a bridge
  into the opening and use its replay rules. Use a follow ask only if the
  active profile allows it. Skip stacked asks and withheld answers.

Use the style guide's [reference-reel review section](../../../docs/viral-hinglish-style.md#reference-reel-review)
when reviewed findings become available.
````

### `.agents/skills/hinglish-viral-script/hook_lint.py`

Pass the first spoken sentence. Exit 0 means the sentence passed the mechanical
checks. Exit 1 flags a generic start, blank copy, or excess length. The rubric
and human review still assess the promise, evidence, and tone.

<!-- BEGIN hook_lint.py -->
```python
#!/usr/bin/env python3
"""Flag filler openers and excess length in one spoken Roman Hinglish hook."""

import argparse
import re
import sys
import unicodedata

MAX_WORDS = 18
_WORD = re.compile(r"[^\W_]+(?:[’'-][^\W_]+)*")
_GENERIC_START = re.compile(
    r"^(?:(?:to+h?|so|guys) )?"
    r"(?:ky+a+ (?:(?:aap(?:ko)?|tum(?:he)?) )?"
    r"(?:ja+a?n(?:ate|te|ti)|pata|maloom)"
    r"|क्या (?:(?:आप(?:को)?|तुम(?:्हें)?) )?(?:जानते|जानती|पता|मालूम)"
    r"|did you know|do you know|have you ever wondered"
    r"|aaj (?:hum|ham|main) (?:(?:[^ ]+ ){1,6}(?:ki|par) )?(?:baat|batayenge|bataunga)"
    r"|namaste dosto|welcome back|hey guys)(?: |$)"
)


def lint_hook(hook: str) -> list[str]:
    """Return actionable messages for the first spoken sentence."""
    normalized = unicodedata.normalize("NFKC", hook).casefold()
    words = _WORD.findall(normalized)
    if not words:
        return ["empty-hook: supply the first spoken sentence"]

    opener = "".join(
        " " if unicodedata.category(char)[0] in {"P", "S"} else char
        for char in normalized
    )
    issues = []
    if _GENERIC_START.match(" ".join(opener.split())):
        issues.append("generic-opening: lead with a specific decision, consequence, or tension")
    if len(words) > MAX_WORDS:
        issues.append(f"hook-length: use at most {MAX_WORDS} words (found {len(words)})")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hook", help="the first spoken sentence, without production notes")
    args = parser.parse_args()
    issues = lint_hook(args.hook)
    for issue in issues:
        print(issue, file=sys.stderr)
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
```
<!-- END hook_lint.py -->

### `.agents/skills/hinglish-viral-script/mahabharata-example.json`

**91 spoken words, about 36 seconds at 150 words/minute.** The six scenes
use the Mahabharata's Bhagavad Gita to teach one choice under pressure. The
exam scenario is a modern illustration. The JSON shows a bound
`ContentPackage` with its teaching excerpt and pending claim reviews.
For a writer envelope that omits `request`, the application binds that
field. Runtime still depends on the spoken delivery.
[Bhagavad Gita 2.47, Sanskrit text and published translation](https://vedabase.io/en/library/bg/2/47/)

The canonical scorer gave all five candidates 34/100 and classified them
as unmatched. Its cue vocabulary is primarily English. The editorial pick
is the marks-stress opener, which puts the cost to prep in the first clause
and promises a way through it. The rank-guessing alternative gives a more
specific habit to show on screen, with the consequence arriving later.
The winning shape is a named problem followed by a reveal.

<!-- BEGIN mahabharata-example.json -->
```json
{
  "schema_version": "1.0",
  "request": {
    "topic": "Mahabharata — Bhagavad Gita 2.47",
    "angle": "How to keep doing your duty when the outcome is uncertain",
    "target_duration_seconds": 36,
    "language": "Roman Hinglish",
    "audience": "Teens and young adults new to Hindu dharma",
    "sources": [
      {
        "source_id": "gita-2-47",
        "url": "https://vedabase.io/en/library/bg/2/47/",
        "title": "Bhagavad-gītā As It Is, verse 2.47",
        "author": "A. C. Bhaktivedanta Swami Prabhupāda",
        "excerpt": "कर्मण्येवाधिकारस्ते मा फलेषु कदाचन । मा कर्मफलहेतुर्भूर्मा ते सङ्गोऽस्त्वकर्मणि ॥ ४७ ॥"
      }
    ],
    "prompt_version": "m6-content-v7",
    "aspect_ratio": "9:16",
    "notes": [
      "The rank and mock-question scenes are modern illustrations."
    ]
  },
  "claims": [
    {
      "claim_id": "action",
      "text": "In Bhagavad Gita 2.47, Shri Krishna teaches Arjun that his right is to action rather than its fruits.",
      "source_ids": [
        "gita-2-47"
      ],
      "confidence": "high",
      "review_status": "pending",
      "human_review_required": true
    },
    {
      "claim_id": "motive",
      "text": "The verse cautions against making the fruits the motive for action.",
      "source_ids": [
        "gita-2-47"
      ],
      "confidence": "high",
      "review_status": "pending",
      "human_review_required": true
    },
    {
      "claim_id": "inaction",
      "text": "The last clause cautions against attachment to inaction.",
      "source_ids": [
        "gita-2-47"
      ],
      "confidence": "high",
      "review_status": "pending",
      "human_review_required": true
    }
  ],
  "script_sections": [
    {
      "section_id": "beat-1",
      "scene_id": "scene-1",
      "narration": "Marks ka stress tumhari prep kha raha hai, aur Gita ka ek shlok raasta dikhata hai.",
      "claim_ids": [
        "inaction"
      ],
      "contains_factual_claims": true
    },
    {
      "section_id": "beat-2",
      "scene_id": "scene-2",
      "narration": "Mahabharata mein Shri Krishna Arjun ko karm samjhate hain. Apne kaam par tumhara haq hai.",
      "claim_ids": [
        "action"
      ],
      "contains_factual_claims": true
    },
    {
      "section_id": "beat-3",
      "scene_id": "scene-3",
      "narration": "Phal matlab result. Shlok kehta hai, sirf result ke liye kaam mat karo.",
      "claim_ids": [
        "motive"
      ],
      "contains_factual_claims": true
    },
    {
      "section_id": "beat-4",
      "scene_id": "scene-4",
      "narration": "Aur yeh raha plot twist. Result pakka nahi, phir bhi apna kaam mat chhodo.",
      "claim_ids": [
        "inaction"
      ],
      "contains_factual_claims": true
    },
    {
      "section_id": "beat-5",
      "scene_id": "scene-5",
      "narration": "Maan lo marks ka stress hai. Rank predict karte rehne se achha, ek mock question solve karo.",
      "claim_ids": [],
      "contains_factual_claims": false
    },
    {
      "section_id": "beat-6",
      "scene_id": "scene-6",
      "narration": "Kal ka result abhi lock nahi hoga. Aaj ka plan ho sakta hai. Agla step likho.",
      "claim_ids": [],
      "contains_factual_claims": false
    }
  ],
  "scene_plans": [
    {
      "scene_id": "scene-1",
      "visual_type": "flow_diagram",
      "search_queries": [
        "A student refreshing a rank portal beside a closed practice notebook"
      ],
      "fallback_visual": "Rank refresh",
      "on_screen_text": "Marks ka stress tumhari prep kha raha hai, aur Gita ka ek shlok raasta dikhata hai.",
      "visual_subject": "A student refreshing a rank portal beside a closed practice notebook",
      "visual_purpose": "Show result anxiety crowding out practice before introducing the verse.",
      "composition": "Stack the rank portal over the untouched notebook with a verse tab between them.",
      "visual_elements": [
        "Rank refresh",
        "Band notebook",
        "Bhagavad Gita 2.47"
      ],
      "card_cues": {
        "kind": "hook",
        "first_word_index": 0,
        "second_word_index": 4,
        "third_word_index": 9
      }
    },
    {
      "scene_id": "scene-2",
      "visual_type": "flow_diagram",
      "search_queries": [
        "An illustrated verse card with Shri Krishna and Arjun in silhouette"
      ],
      "fallback_visual": "Shri Krishna",
      "on_screen_text": "Kaam par haq",
      "visual_subject": "An illustrated verse card with Shri Krishna and Arjun in silhouette",
      "visual_purpose": "Identify the teaching and the right to act.",
      "composition": "Place the silhouettes above the verse reference and action label.",
      "visual_elements": [
        "Shri Krishna",
        "Arjun",
        "Kaam par haq"
      ],
      "teaching_cues": {
        "first_word_index": 2,
        "second_word_index": 4,
        "third_word_index": 10
      }
    },
    {
      "scene_id": "scene-3",
      "visual_type": "comparison",
      "search_queries": [
        "A practice notebook beside a scorecard"
      ],
      "fallback_visual": "Phal",
      "on_screen_text": "Phal ka matlab",
      "visual_subject": "A practice notebook beside a scorecard",
      "visual_purpose": "Make the difference between the work and the fruit of the work visible.",
      "composition": "Place Phal above Result on the scorecard, then bring the notebook into focus.",
      "visual_elements": [
        "Phal",
        "Result",
        "Kaam"
      ],
      "teaching_cues": {
        "first_word_index": 0,
        "second_word_index": 2,
        "third_word_index": 10
      }
    },
    {
      "scene_id": "scene-4",
      "visual_type": "comparison",
      "search_queries": [
        "A rank status showing pending beside a hand opening the practice notebook"
      ],
      "fallback_visual": "Result pending",
      "on_screen_text": "Kaam jaari rakho",
      "visual_subject": "A rank status showing pending beside a hand opening the practice notebook",
      "visual_purpose": "Show that uncertainty can coexist with continuing to act.",
      "composition": "Stack a pending score on top of a notebook that opens at the bottom.",
      "visual_elements": [
        "Result pending",
        "Notebook khuli",
        "Prep jaari"
      ],
      "teaching_cues": {
        "first_word_index": 5,
        "second_word_index": 10,
        "third_word_index": 12
      }
    },
    {
      "scene_id": "scene-5",
      "visual_type": "flow_diagram",
      "search_queries": [
        "A mock exam page with one practice problem selected"
      ],
      "fallback_visual": "Rank prediction",
      "on_screen_text": "Ek mock question",
      "visual_subject": "A mock exam page with one practice problem selected",
      "visual_purpose": "Illustrate applying the teaching to a concrete next action.",
      "composition": "Move down from a rank prediction on a phone to one marked practice problem.",
      "visual_elements": [
        "Rank prediction",
        "Mock paper",
        "Ek question"
      ],
      "teaching_cues": {
        "first_word_index": 6,
        "second_word_index": 13,
        "third_word_index": 14
      }
    },
    {
      "scene_id": "scene-6",
      "visual_type": "comparison",
      "search_queries": [
        "A closed results tab beside an open planner"
      ],
      "fallback_visual": "Kal ka result",
      "on_screen_text": "Agla step likho.",
      "visual_subject": "A closed results tab beside an open planner",
      "visual_purpose": "Prompt the viewer to choose and write one next action.",
      "composition": "Show a pending result above a to-do line, then reveal the spoken prompt.",
      "visual_elements": [
        "Kal ka result",
        "Aaj ka plan",
        "Agla step likho."
      ],
      "card_cues": {
        "kind": "close",
        "first_word_index": 2,
        "second_word_index": 9,
        "third_word_index": 13
      }
    }
  ],
  "metadata": {
    "title_options": [
      "Marks Ka Stress Aur Gita Ka Ek Shlok",
      "Result Pending Hai. Prep Ka Kya?",
      "Gita 2.47 Ka Plot Twist",
      "Kaam Par Haq, Phal Par Nahi",
      "Rank Ki Tension Se Ek Mock Question Tak",
      "Gita Ka Karma Shlok Exam Prep Mein",
      "Result Ka Wait Aur Tumhara Agla Step",
      "Mahabharata Ki Ek Seekh Exam Season Ke Liye",
      "Jab Rank Ka Stress Prep Rok De",
      "Shri Krishna Ki Seekh Ka Ek Everyday Example"
    ],
    "description": "Bhagavad Gita 2.47 ki ek Hinglish paraphrase, exam prep ke example ke saath. Shlok: https://vedabase.io/en/library/bg/2/47/",
    "call_to_action": "Agla step likho.",
    "tags": [
      "Bhagavad Gita 2.47",
      "Mahabharata",
      "Hindu dharma",
      "Hinglish"
    ]
  },
  "thumbnail_brief": {
    "text_options": [
      "Result Pending"
    ],
    "visual_direction": "A rank portal open above a closed practice notebook.",
    "accessibility_description": "A pending exam result and an untouched notebook appear together."
  },
  "hook_options": [
    "Marks ka stress tumhari prep kha raha hai, aur Gita ka ek shlok raasta dikhata hai.",
    "Gita ka karma wala shlok exam prep chhodne ka excuse bhi kaat deta hai.",
    "Rank guess karte karte prep ruk gayi, aur Gita ka ek shlok isi choice par fit baithta hai.",
    "Gita ke karma wale shlok ka aakhri hissa tab kaam aata hai jab result uncertain ho.",
    "Mock question solve karna rank refresh karne se harder lag raha hai, toh Gita ka yeh shlok suno."
  ]
}
```
<!-- END mahabharata-example.json -->
