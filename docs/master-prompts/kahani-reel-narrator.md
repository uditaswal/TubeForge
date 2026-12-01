# Master prompt: Hindi story reel (Kahani)

For the operator. Two layers, and which one a thing belongs in matters:

| Layer | Where it lives | Applies to | Put here |
|---|---|---|---|
| **Craft rules** (line length, stakes question, dialogue, escalation, closing maxim) | `yt-script/kahani-v1.md`, read by the writer on **every** Kahani job | all topics, automatically | already done: do not paste it again per topic |
| **Delivery** (tight timing, drone bed, closing boom) | Settings → Kahani Shorts → "Use the reel delivery" | the next Short | one switch, off until you have listened |
| **This topic's story** | the topic brief (Studio "Story / brief", Batch plan `concept`) | one episode | the template below |

Why not paste the craft rules into every topic: it repeats text that the writer already receives, it drifts between topics, and a rule you improve later would have to be edited everywhere. The skill is the single place; the topic brief carries only what is specific to the story.

## Topic brief template (paste, then fill the brackets)

```
Episode: [number] — [one line: what happens]
Source retelling to follow: [book / edition / author] (cite it in sources)

Stakes (open with this as ONE question that carries the crisis):
  [who is in danger and what has already gone wrong, in under 15 words]

The turn (the surprising question or condition that changes the plan):
  [who asks it, to whom, the exact question]

Dialogue worth keeping (speaker + line + the other side's one-line reaction), 2-3 exchanges:
  1. [speaker]: [line]  /  reaction: [line]
  2. ...

The instruction (a concrete number or place the hero is given):
  [e.g. four herbs, between two named mountains]

The obstacle:
  [what goes wrong]

The bold solution:
  [the unexpected move]

Payoff:
  [what it changes, one fact]

Grace note (optional, one short line):
  [the quiet aftermath]

Closing line (a maxim of at most 10 words that this story has earned):
  [the line, or "writer proposes three options"]

Must not appear: [names, details, humour about deities, anything unsourced]
Next part queued: [yes / no]
```

## Series guidance (paste once into the series profile's "AI editing guidance", when that field exists on dev)

```
Hindi story reel. Use the reel narrator style of kahani-v1: stakes in the opening question, setup lines of 10-15 words then action lines of 2-6 words,
dialogue as small scenes (reported speech, no quotation marks), an escalation ladder with a concrete number or place, honorifics (जी) rather than
exclamations, and a closing maxim of at most 10 words with nothing after it. Keep the same narrator voice across episodes.
```

## Where it should surface in the UI (recommendation)

1. **Already in the UI:** the delivery switch (Settings). Honest and reversible.
2. **Next, on the series profile** (Codex's branch `codex/test-resource-review`, not on dev yet): a "Story style" choice (Kahani reel / standard) that selects the pipeline, the writer style and the delivery together, plus the series guidance text above. Do not make operators remember three separate toggles.
3. **Next, in Batch plans and Studio:** a topic-brief template button that inserts the block above, so every episode brief has the same shape.
Not recommended: a free-text "master prompt" box that is pasted into every request; it duplicates the skill and cannot be checked. These UI items touch Codex's unmerged series work: add them there, not here (`docs/render-spine.md`, "Series layer integration").
