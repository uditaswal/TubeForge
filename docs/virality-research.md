# Virality research for Hindi story Shorts (2 Dec 2026)

Purpose: decide what the script writer should aim for and what the application may score. **Nothing here is verified against this channel's own
retention data**; treat every structural point as a hypothesis. No creator's script was copied.

## What is supported
- **Instagram's own statement:** Adam Mosseri (Jan 2025) named watch time, likes and sends as the top ranking signals, and said to watch
  average watch time, likes per reach and sends per reach. Sends reach new people; likes reach followers. (Secondary: Buffer, Later, Sprout.)
- **The first seconds gate distribution:** several guides report that early swipe-aways throttle a Reel; the "60% pass three seconds" benchmark
  is unofficial and unconfirmed by Instagram.

## What is only anecdote (do not state as fact)
- "Sends weigh 3-5x a like": marketing blogs only, no primary source found.
- Open-loop endings (the last line pays off the first) raising rewatches (one creator reported 4% to 21%); a CapCut guide says a loop count alone is not
  stated to affect recommendations; retention plus sends and comments is the better signal.
- First-three-second retention correlating 0.84 with overall performance: one author's 120 videos, not a study.
- Placing the promise early and delivering it at the end, so a call to action is not only seen by finishers.

## What was not found
No verified million-view example for narrated Hindi mythology Reels, and no peer-reviewed test of "follow for daily" endings or comment questions.
Searches for Mahabharat or Hanuman Reels returned mostly agency pages (Bal Hanuman animation, an AI Mahabharat series, devotional song Reels).

## What the application does with it
`providers/content/virality.py` scores a finished Kahani script out of 100 on seven checks and records the result in `content_package.json` (`virality`):
question hook (20), hook of 14 words or fewer (10), hook answered by its own key words in the last scenes (20), a turn in the middle (10), short sentences
(10), one question to the viewer (15), one follow-for-daily-kahani line (15). It is advisory and never rejects a script or triggers a paid retry.
The Kahani writer prompt carries the same brief (`VIRALITY_BRIEF`). The accepted Hanuman Short scores 70/100: it has the hook, the payoff and the turn, and
lacks the viewer question and the follow line. Existing `check_plan` rules (question opening, legacy ending, no promised next part unless queued) are unchanged.

Sources: [Buffer](https://buffer.com/resources//instagram-algorithms/), [Later](https://later.com/blog/instagram-reels-algorithm/),
[CapCut loops](https://www.capcut.com/create/looping-narrative-hooks-watch-time), [CapCut cliffhangers](https://www.capcut.com/create/cliffhanger-endings-short-form-video-series).
