# Series profiles (review branch)

These controls are implemented in the review branch and await signed-in acceptance/deployment. Developer dashboard: `http://127.0.0.1:62065`.

1. Open **Batch plans → Series profiles**. Create an ID such as `mahabharat-series`, name it, and select the existing account group in Accounts. The series stores that group reference and snapshots its connections. Account credentials stay in Accounts. Connect accounts there before delivery.
2. Choose production profile `kahani` for Mahabharat (Hindi `hi`), and voice/music defaults (listen in the existing Studio media library), guidance and default description. Set timezone, daily slots and manual or deadline dispatch preference. Save the profile.
3. Select the profile and an optional calendar start date, validate a markdown batch, inspect the assigned episode numbers/times and commit. Explicit episode fields override defaults. Profile changes affect future imports.
4. Edit pending episodes using **Edit episode**. After production starts, use the existing generation's script/preview revision tools. Exact-script mode preserves supplied words; assistance mode permits the configured writer to revise them.
5. Use Day review to inspect/approve exact artifacts and prepare a publishing draft for one or both destinations. In Publishing, edit destination titles/descriptions/tags and inspect the video and account identities.
6. For manual dispatch use existing Submit/Schedule controls. For deadline dispatch review the exact draft, select its slot, set the earlier automatic dispatch deadline and arm it. Profile preferences prefill episode timing. The publisher submits the saved reviewed text when due, even if no further operator edit arrives.
7. Return to manual before dispatch using **Return to manual dispatch**. Editing saved draft text invalidates its old review/deadline; review and arm again. After remote submission, inspect delivery-specific controls: a local preference change cannot recall an already submitted remote post.

The worker reuses the existing durable publisher and exact review checks. New uploads wait for earlier series episodes to be confirmed public on required destinations. A private YouTube receipt does not advance a story. Credentials, platform capability, disclosure, cadence and public scheduling prerequisites remain enforced. An expired release slot or changed metadata needs attention rather than a retry loop. Instagram adapter qualification and full signed-in acceptance remain unfinished; no live publication is established by this document.

## Request AI script changes

In a pending generation's script review, enter revision guidance and choose **Ask AI to revise script**. The existing worker queues a new revision using the same writer, script context and captured sources. The previous job is retained with its artifacts and marked superseded/cancelled; the batch episode points to the new job. Review the returned script before continuing. This button does not run AI in the HTTP request, carry an approval forward or accept a request from an exhausted/failed job. The rounds limit is editable in Settings. Live writer acceptance remains pending.
