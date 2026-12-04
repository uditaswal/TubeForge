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
