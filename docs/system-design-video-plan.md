# System design for the AI era — video plan (10 Dec 2026)

Operator request: a ProtoTech long video (40+ min), a 60–90 s Short, thumbnail, carousel, SRT, quizzes, notes (several high-quality `.md`
docs reachable from the dashboard), Google Chirp 3 HD voice, new SFX where they fit, the same music as before (City Lights, Snoozy Beats),
a slightly changed template (animation, moving background, whiteboard explanations, points shown on screen), Python code, hotel/shop
analogies, the "AI can write code, but you must understand the infra" angle, a "Claude said so" meme if one can be sourced honestly,
and a close that asks viewers to comment which language the next implementation videos should use.

## Research (what to learn from, not copy)
Most-viewed system-design videos (vidIQ search by view count, 10 Dec 2026): freeCodeCamp *System Design Concepts Course* 3.3 M (53 min, chaptered
by concept); Aced *APIs Explained in 4 Minutes* 3.1 M (a non-technical analogy at 1:52); Gaurav Sen *Primer* 2.2 M (9 min, ten terms) and
*WhatsApp* 2.1 M (starts from requirements, one problem); Ashish *30 Concepts* 2.0 M (title promises a transformation: "was HARD until…");
NeetCode *20 Concepts in 10 Minutes* 1.8 M; ByteByteGo 59-second Short 2.05 M (animated diagram, one idea).
What they share: a numbered promise in the title; one diagram per idea; an everyday analogy before the jargon; chapters; each concept ends
with the trade-off, not a definition; a fast first minute with stakes.
The reference transcript (attached by the operator, `v3yiCJl77U8`, 17 min, 11 lessons, grounded in *Designing Data-Intensive Applications*) opens
with stakes (three real outages), promises the route, then "Lesson N" with one example each and a comment question every few lessons.
How the fast-explainer style works (Fireship-type; third-party analyses only, no official source): cold open with a claim, relentless pace,
dry jokes, meme or screen cuts every few seconds, code on screen, no filler. We use the pacing and the on-screen cut rhythm, not any wording.
**Where ours is different/better:** slower and example-first (a hotel and a corner shop carry every concept), 24 topics instead of 11
(adds caching, CDN, rate limits, capacity maths, disaster recovery, and "how to talk to your infra team"), Python code for each idea,
a worked end-to-end design (a hotel-booking system), a stronger "why now" (AI writes the code, you still own the infrastructure decision),
and notes so nobody has to pause to write.

## Chapters (target 40–45 min, about 6,500 spoken words)
c00 cold open · c01 why this matters now · c02 the one diagram (hotel) · c03 reliable/scalable/maintainable · c04 why systems break · c05 shipping safely
· c06 scaling up vs out · c07 stateless + load balancer · c08 caching and CDN · c09 SQL vs NoSQL · c10 transactions · c11 indexes · c12 replication and sharding
· c13 CAP and consistency · c14 how databases store data · c15 special databases · c16 monolith vs microservices · c17 how services talk · c18 queues and retries
· c19 rate limiting · c20 capacity maths ("how many servers, and why") · c21 observability and recovery (RTO/RPO) · c22 design a hotel booking app · c23 talking to your infra team · c24 recap and next videos.

## Tasks (owner hint; "do T3" works for Codex or Claude)
- **T1 Research + plan** (done, this file). Sources are cited above; no numbers from it are used on screen without a source line.
- **T2 Script** `config/longform-tech/system-design/script.lf` + `spec.json`: Claude writes; every real incident or figure goes in `research.md` with a source before it is spoken.
- **T3 Template:** a new `theme: "motion"` (moving mesh background, drifting nodes, accent glow), reusing existing scene kinds; whiteboard boards from Codex images; a `chat` scene for the "Claude said so" meme (our own drawing, labelled illustrative).
- **T4 Art:** Codex, one whiteboard image per concept analogy (hotel desk, kitchen tickets, branch hotels…), catalogued, skipped if present.
- **T5 Dry run** (free) → inspect the contact sheet → fix. **T6 Voice + render** (Chirp, paid, cached per chunk) in chapter slices; QA after each.
- **T7 Short** (60–90 s, Chirp) ending with the watch-the-full-video hook; **T8 thumbnail** per `docs/thumbnail-style.md`; **T9 carousel** (`docs/carousel.md`).
- **T10 SRT + quizzes** from the timeline (`quiz.json`, `quizzes.md/csv`). **T11 Notes:** `docs/system-design-notes/*.md` (one per topic group) attached to the generation as a Generations "notes" file kind so they download from the dashboard.
- **T12 Attach to Generations**, description with credits, tags, end screen (10 s).
Out of scope here: implementing the concepts in a codebase (promised for the next videos), publishing, any paid call other than Chirp 3 HD.

## Honest limits
The meme: no internet "Claude said so" image will be downloaded (rights unknown); we draw our own. Rendering a 40-minute 1080p video takes hours on this host (3.7 GiB RAM, one heavy job at a time), so rendering is staged and checked per chapter.
