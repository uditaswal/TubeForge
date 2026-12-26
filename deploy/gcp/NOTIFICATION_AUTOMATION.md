# Series review notifications — proposed, NOT STARTED

Operator request (22 Dec 2026): run multiple series plans, including Mahabharat and DSA, and send a Telegram update after each finished video. Allow 30 minutes for the operator to review, pause, or provide suggestions; if there is no action, begin the next video in that series. A Gmail notification can be a later optional channel. Telegram is the preferred first implementation. This note is a proposal, not a running integration or approval to publish.

## Intended behavior

- Telegram notification includes series and episode, exact artifact/revision, technical QA result, known cost, review link, deadline and actions: review, pause series, feedback, and start next now. Bot setup must be private to the operator's verified Telegram user/chat; never put bot tokens in Git, logs or notifications. Do not send messages without explicit authorization and successful configuration.
- A human review and permission to continue production are separate states. Timeout permits the next episode; it never means approval of the previous video and never permits publishing. Human approval must bind to the exact reviewed artifact.
- Successful technical QA and confirmed notification delivery start the 30-minute window. Failure of generation, required QA or notification delivery pauses the series and alerts through an available channel; no timeout-based continuation from an undelivered notice.
- A pause prevents the next launch. How pause interacts with an already running video, whether other series continue, feedback handling, review links accessible from a phone and approval to incur ongoing paid costs remain operator decisions before implementation.
- Persist UTC deadlines, pending notifications, operator decisions and job identity in the existing durable job/database system; recover after restarts. Use transactional claim/lease, idempotent notification delivery and fencing to prevent duplicate launches. Process a pause racing the deadline deterministically. Record audit events without message secrets.
- Reuse existing production pipeline and approvals. Account for per-run, daily and per-series spend, quotas, concurrency, number of unreviewed videos and a global pause. Default to conservative limits until the operator chooses values. Never auto-reset writer allowances.
- Telegram messages are not secret chats; do not include credentials or private material. Use an authenticated private review link, not a public bucket or a loopback URL that cannot work from a phone. Confirm retention and access policy.

## Acceptance before use

Simulate delivery failure, duplicate updates, pause versus deadline, late feedback, worker restart, job failure, budget exhaustion and Telegram unauthorized user. Verify no duplicate paid request or automatic publication. Then obtain explicit permission for a bounded end-to-end pilot and review the real output. No Telegram bot, webhook, scheduler, user token or cloud resource is created by this note.
