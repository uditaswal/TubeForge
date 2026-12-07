# Long-form tech videos (ProtoTech, 16:9) — plan

Status: **NOT STARTED** (engine). Script **DRAFT** awaiting operator review: `config/longform-tech/payment-observability/script.md`.
Branch/worktree: `feat/longform-tech-observability` at `../tubeforge-longtech` (from `dev` 6ad19076).
Operator request 7 Dec 2026: a 15+ minute English explainer on observability for ProtoTech, made by extending the tech-Short animation engine
to native 16:9, with Codex pictures, sound effects, Google Chirp 3 HD narration. This reopens "landscape" (frozen in HANDOFF) for this pipeline only.

## Lessons carried in (from Kahani/series/long-form reviews)
- No padding: every beat serves the title question; shorten rather than pad (`feedback-no-padding`).
- Modest, caused SFX; no whoosh on every cut. Two meaningful motifs only.
- Real word alignment, not character-proportional estimates (the tech Short's captions drift).
- Sharp pictures: single-image Codex calls for hero art, no 836×470 sheet panels upscaled; encode at a bitrate that holds text (≥ 8 Mbps at 1080p).
- Native landscape composition; never stretch a portrait canvas.
- No `[whisper]`-style voice effects. Nobody claims creative acceptance without a full watch and listen.
- Deliver with a hosted review link + tunnel command and an `scp` path for the full-res file.

## Tasks
| # | Task | Owner hint | Depends | Acceptance / evidence |
|---|---|---|---|---|
| T1 | Operator reviews and approves the script (or asks for edits) | operator | — | exact script hash approved |
| T2 | `rendering/tech/frames.py`: canvas size from spec (`1920x1080`), chapter-by-chapter render with cache (a voice edit re-renders only its chapter) | Claude | — | unit tests; 10 s landscape stub renders; memory/time measured |
| T3 | Long-form scene kit (HTML/GSAP-free declarative, same `data-in` model): service map, waterfall, header anatomy, bar breakdown, buckets, fan-in/out, dual timeline, code/JSON card, dashboard tiles, chapter card | Claude (+ Codex for coding help) | T2 | stills contact sheet of every kit scene at 1920×1080, viewed |
| T4 | Chirp voice per beat with pause markup check + per-chapter speaking rate; real alignment via `media/word_timing` | Claude | T1 | voice-check bill shown first; alignment covers every word |
| T5 | Codex art: ~8–10 single-image calls (phone hero, three investigator cards, ledger, hairball, thumbnail base) through the catalogue | Codex | T1 | contact sheet viewed; no lettering/logos |
| T6 | SFX cue list from `script.md` → `real-sfx`/earshot takes placed on measured cue times; music bed (licensed) carved/ducked by the spine | Claude | T3, T4 | `earshot timeline` + `critique` report; loudness −14 LUFS, TP ≤ −1.5 |
| T7 | Assemble, mux, chapter markers, thumbnails (16:9), description with chapters from measured times | Claude | T3–T6 | full decode, contact sheet, `check_final`-style measured gates |
| T8 | Host for review (port + tunnel), import to Generations read-only | Claude | T7 | operator watches/listens; nothing published |

## Cost before spend (needs a go-ahead)
- Chirp 3 HD: ~14,300 characters ≈ US$0.43 at US$30 per million (before any free allowance). This month's films used ~37–38k of the 60,000-character cap,
  so this fits with ~8k to spare; re-synthesis after edits is only the changed beats (cache).
- Codex images: about 8–10 single calls on the operator's Codex plan (no per-call charge known; rate limited, ~1 min each).
- vidIQ research used 15 credits (two searches, one transcript).
