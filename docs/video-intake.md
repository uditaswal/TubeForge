# Video intake questionnaire

Every time the operator asks for a video (a link, pasted text or an idea plus "make/generate/create ... video/Short/clip"), Claude first answers
with a **pre-filled questionnaire** and waits for `go` or edits. It is wired as a Claude Code `UserPromptSubmit` hook, so it fires before
Claude starts any work.

| Piece | Where |
|---|---|
| Hook (stdlib only, never blocks a prompt) | `scripts/hooks/video_intake.py` |
| Registered in | `.claude/settings.json` (`hooks.UserPromptSubmit`, tracked in git) |
| Questions and default answers (edit this) | `config/video-intake/questions.json` |
| Tests | `tests/test_video_intake_hook.py` |

## What you see
Claude replies with the captured **input** (links, your brief) and these lines, **yes by default**: long video, Short (60-90 s), SRT,
thumbnail, description + credits + AI disclosure, tags (one comma-separated line), quiz (long videos), carousel, 10 s end screen, add to Generations.
Auto items: template (a look that differs from `docs/style-ledger.md`), song (licensed, never a Content-ID song). Voice: Google Chirp 3 HD.
**Upload/publish is always NO** and needs its own approval. Claude also states the paid steps first (Chirp characters, Codex pictures, writer calls).
Reply `go` to accept, or change any line ("no carousel, song: calm piano, only Short").

## Switching things off in the request itself
`no srt`, `without carousel`, `skip quiz`, `only short`, `only long video` in your message pre-fill those answers as NO.
`skip intake` (or starting the message with `/`, or `intake: go`) bypasses the questionnaire.

## Notes
- The match is deliberately generous (verb + video word, or a link + video word). If a message is a fix, a question or about an existing video, Claude is told to ignore the reminder.
- Change defaults by editing `questions.json`: `yes`/`no` for checkboxes, free text for `auto` rules. No code change needed.
- The hook is for Claude Code sessions in a checkout that contains it (`dev` and branches from it); start a new session or run `/hooks` once after pulling it.
- Codex follows the same list through AGENTS.md ("Video intake").
