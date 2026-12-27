# Publishing with vidIQ: how to use it

Dashboard: **Publishing** (`http://127.0.0.1:62065/#publishing`); the old `/release` link redirects there. The vidIQ switch, saved balance and briefs are in **Settings**. Command line: `python3 scripts/publish_cli.py`
(runs inside the `web` container; `vidiq on|off|status` runs on the host). Every command takes `--dry-run`.

| Step | Command |
|---|---|
| Save made-for-kids and AI disclosure once | `defaults --made-for-kids no --ai-disclosure yes` (your choice of values) |
| Prepare a draft | `prepare --account ID --file data/…mp4 --title … --description-file … --tags a,b --thumbnail … --srt …` |
| Upload as unlisted (standing approval) | `upload-unlisted POST` |
| Propose a release time | `set-schedule POST --at 2027-01-05T18:30:00+05:30` |
| **Release (operator only)** | `approve POST youtube` or `approve POST instagram`: asks your password in a terminal |
| Look, cancel, retry thumbnail/captions | `status`, `cancel POST`, `extras POST` |
| Quizzes (no API) | `quizzes-entered POST` after you add them in YouTube Studio |

- An approval covers the exact file hash, metadata and time. Any change needs a new one.
- If YouTube reports anything other than `unlisted` after the upload, the post stops with a `STOP:` message.
- A lost upload reply is left as "unknown outcome" and is never sent again by itself. Check YouTube Studio.
- Instagram gets no call, not even a container, before your approval.
- The Claude hook blocks `approve` from an agent. It is a guard in this repository, not an operating system control.
- vidIQ research is done by the agent (`docs/vidiq/README.md`); the server only reads the saved files.

## Connect the accounts (operator)
**YouTube (Prototech):** tunnel `ssh -L 62065:127.0.0.1:62065 <server>`, sign in at `http://127.0.0.1:62065`, open Accounts and
connect the Prototech row. Approve all three scopes (the new one is `youtube.force-ssl`; if Google refuses it, add it on the
consent screen and keep your account as a test user). Confirm the channel name TubeForge shows.

**Instagram** (the account must be Business or Creator):
1. Meta app: rotate the app secret, add the account as Instagram tester and accept the invite, and set the redirect URI to
   `https://localhost:62065/oauth/instagram/callback`.
2. In `tubeforge-dev/.env`: the new secret and `TUBEFORGE_INSTAGRAM_OAUTH_REDIRECT_URI` with that same address. Then
   `docker compose up -d web publisher-worker` (a plain restart does not reload `.env`).
3. Tunnel `ssh -L 62065:127.0.0.1:62065 <server>`, sign in at `https://localhost:62065` (accept the self-signed
   certificate warning) and connect Instagram from Accounts. The compose `front` service answers both HTTP and HTTPS on
   that port; YouTube still uses `http://127.0.0.1:62065`.

Token, quota and thumbnail checks: `docs/vidiq-publishing-t1.md`.

## How a video becomes public

Every upload is **unlisted** first. **Settings → Publishing** chooses what happens next:

| Rule | What happens |
|---|---|
| Only with my password (default) | Nothing becomes public or scheduled until you approve that exact video with your password. |
| Unlisted, then public after 24 hours | The publisher worker makes it public 24 hours after YouTube confirms the upload. Reviewing it in that time is your responsibility. |

- Turning the automatic rule on asks for your password once; it then stays until you change it. Agents must not change it.
- It applies to uploads made **while it is on**. Videos uploaded earlier stay unlisted.
- To stop one video: **Keep unlisted** on its Publishing card. Choosing a release time also takes it out of the automatic rule.
- Switching back to the password rule stops everything pending, even if you turn the automatic rule on again later.
- If the video is no longer unlisted on YouTube (for example you made it private), it is left alone.
- A refused change is retried hourly, three tries in all, then left unlisted with the reason on the card.
- YouTube only; Instagram always needs your approval. Needs the `publisher-worker` service running.

## Quiz file
A long video with `quiz.json` gets `quiz.md` (and `quizzes.csv`) from `scripts/longform_tech/make.py`. Shorts get none:
the quiz limits (4 or more, none in the first or last 30 s) cannot fit, and Shorts quiz support is not confirmed.

## Playlists
`python3 scripts/publish_cli.py playlist <post> --name "Mahabharat" [--create] [--dry-run]` adds a verified upload to the
channel's playlist (exact title first, else the single title containing the name). A missing playlist is created only with
`--create`, as unlisted. An unlisted video is never added to a public playlist: that would show it to anyone, so add it
after approving the release.
