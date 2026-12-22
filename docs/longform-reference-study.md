# Long-form tech: what two reference channels do, and what we changed (10 Dec 2026)

References: [@ZacharyLLM](https://www.youtube.com/@ZacharyLLM) with
[System Design in 44 minutes](https://youtu.be/AhPWujejHCs), and Arjay McCandless,
[Is Rust actually faster?](https://youtu.be/yt5_sCEIpIo). Method: both videos downloaded, auto captions read, frames
sampled into contact sheets, pace measured. We copy **techniques**, never their wording, drawings or thumbnails.

## Numbers
View counts are as read on 10 Dec 2026.

| | Zachary Huang | Arjay McCandless | Ours before |
|---|---|---|---|
| Video | 43:42, 1080p30 | 11:29, 1440p60 | 40:01, 1080p30 |
| Subscribers / views | 78.7k / 254k (about 2 weeks) | 139k / 2.2k (day of upload) | unpublished |
| Speech rate | 148 words/min | about 266 words/min | 158 words/min |
| Half-seconds with a visible change* | 46% | 97% (webcam) | 42% |
| Presenter | none (voice + drawings) | webcam in a corner | none |

\* a 160x90 grey copy at 2 frames/s; a change counts when more than 0.2% of pixels move by over 24 levels. It is a rough
motion signal, not a quality score. Our pace is already close to Zach's, so **pace was not the problem**.

## What the channels' view counts say
- **Topic matters more than anything we render.** On the same channel with the same template, videos range from a few
  thousand to 362k views. System Design (254k) and Deep Learning (362k) are far above Calculus or Reverse KL (3k-16k).
- **Zach uses one repeated package**: title "Give Me N Minutes, I'll Make X Click Forever", and a thumbnail with the topic
  in huge yellow/white letters over a dense labelled diagram. Many videos were published close together, so one viewer has
  somewhere to go next.
- **Arjay's best videos are experiments with a number in the title**: "Which Programming Language Can Handle the Most Users
  on a $12 Server?" (858k), "I Asked Expert Programmers to Max Out a $12 Server" (769k). The viewer wants a result, not a lesson.

## Zachary Huang: structure
**First 75 seconds**
1. 0:00 the promise as full-screen text.
2. About 0:05 the **finished** architecture diagram, so the destination is visible.
3. The viewer's pain ("you're told to memorise it", a blank whiteboard in an interview), then "that's not your fault".
4. The method: one small app, one running story (a team that cannot pick lunch), grown from 10 users to a million. "Every time
   it breaks, we add the one box that fixes it."
5. The route in three parts, shown as one board with nine ideas.

**Every section**: story event, what breaks, a number that shows it, the fix, the name of the fix, its new cost, one spoken
"key idea", "that's X done", and a question that opens the next section. Jargon arrives **after** the problem.

**Ending**: follow one request through the whole diagram, five questions to use on a blank whiteboard, and a callback to the
opening joke.

**Picture**: one layout kept for a whole section (title "Topic · plain definition" top left, pseudocode left, diagram right).
Dots flow along every wire. The line of code being discussed is highlighted. Broken things get a red cross, repaired ones a
green tick. Before/after pairs sit side by side. A tiny drawn scene (a phone ringing at 3:00) carries the stakes.

## Arjay McCandless: structure
- Opens on the question in the viewer's head, shows real headlines as evidence, then says what was tested.
- Teases a surprising result early ("only one of the two was useful end to end") and promises a checklist at the end.
- Empty boxes with "?" show how many items are coming; they fill as he speaks.
- Bar charts build one bar at a time, with unknown bars marked "?".
- Admits the costs, then ends on a seven-question checklist, applied to both experiments. Sponsor read mid-video.
- Thumbnail: face, two logos, one number with an arrow ("87s -> ?").

## What was wrong with our video
- Chapter cards were 1.6 s of text. Nothing connected 39 chapters into one system.
- The cold open held "2 questions" on a bare screen for about 20 s, and never showed what the viewer would get.
- Many frames used a third of the screen with small type; upcoming items at 16% opacity read as an empty slide.

## Implemented (spec `story`, system design video only)
| Technique | What we did |
|---|---|
| One diagram that grows (Zach) | Each chapter opens for 3.4 s on the Hotel Aurora system: parts so far, the new part in amber, and the question the chapter answers. Later parts stay as faint outlines. |
| Destination first (Zach) | "2 questions" became the system building itself under "How many servers? And why that many?". |
| Route as a board (Zach) | The intro lights each of the five parts of the diagram as it is named. |
| Open loops (both) | Each of the 38 chapter cards asks a problem question. These are on screen only; the narration is unchanged. |
| Always moving (Zach) | Dots flow along every wire of the system map. |
| Show what is coming (Arjay) | Upcoming diagram parts, table rows, pointer items, compare columns and terminal rows are faintly visible. **Not yet** bullet lists and step checklists: those still start from a bare heading. |
| Readable on a phone | Larger type for lists, comparisons, steps, chat and diagrams; shorter scenes centred. |
| Chat that moves | The first question types itself and the AI shows "thinking" dots before replying. |
| Thumbnail B | `thumb_map.html`: huge topic words over the system diagram, for YouTube "Test & compare" against the current one. |

Narration and voice are unchanged, so the change cost no paid calls. Videos without `story` in their spec look as before.

## State of the render (11 Dec 2026)
- All 101 scenes and 38 chapter cards checked as stills: no page errors, no overlapping boxes or clipped labels.
- Full render **not finished**: 7 of 21 two-minute segments (14 of 40 minutes) when the 2-hour background limit stopped it,
  about 15 minutes of work per segment. The preserved old segments lack input fingerprints; new renders use separate fingerprinted segment folders and leave older files untouched.
- The 14-minute preview (new picture, the existing mix; scene times and effects are identical) decodes cleanly at -14.9 LUFS.
- Same motion measure on those 14 minutes: 47% of half-seconds change (43% before); the longest still hold is 8 s in both.
  So the gain is in what is on screen, not in how often it moves.

Historical resume command (review the inputs and output directory before use; the long-form assets were preserved under `data/longform-tech/preserved-system-design-lfref`):
```bash
TMPDIR=$HOME/tmp PYTHONPATH=src nohup .venv-benchmark/bin/python scripts/longform_tech/make.py config/longform-tech/system-design \
  data/longform-tech/preserved-system-design-lfref --stages frames,audio,mux,describe,quizzes \
  --music-root data/music >> data/longform-tech/preserved-system-design-lfref/render.log 2>&1 &
```

## Not done: needs new narration (paid Chirp) or a decision
1. **Spoken hook.** Proposed opening, about 450 characters: "Your AI just built the whole app. Three databases, a hundred
   pods. Could you defend even one of them? By the end of this video you can point at every box and say why it is there.
   We take one hotel from its first guest to a very bad Friday, and each time something breaks, we add the one thing that fixes it."
2. **Spoken section endings.** One "key idea" line plus the next problem question per chapter, about 6,000 characters
   across 38 chapters. This is the largest retention technique still missing.
3. **Title.** Keep our own voice, do not reuse his formula. Options: "System Design From Zero: Why Every Box Is There" ·
   "Your AI Picked 100 Pods. Was It Right? (System Design)" · "System Design: One Hotel, Every Box Explained".
4. **Next video as an experiment (Arjay).** Measure something real and put the number in the title, for example "How many
   bookings can one $6 server take?", with a load test of the notes' Python code. Needs a server to test on.
5. **A series with one template.** Publish "Databases", "Caching" and "Queues" in the same thumbnail and title style, so a
   viewer has a next video.

## After publishing: how to know whether it worked
In YouTube Studio check, after 48 hours and 7 days: click-through rate (compare the two thumbnails), the share of viewers
still watching at 0:30 and 1:00, and the largest drop in the retention graph with the scene at that second. Change one thing
per video. None of the techniques above guarantees views; these numbers say which of them helped on our channel.
