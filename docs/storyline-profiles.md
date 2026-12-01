# Series profiles (review branch)

These controls passed the fixture-backed signed-in browser workflow on the review branch; deployment and real-provider acceptance remain pending. Developer dashboard: `http://127.0.0.1:62065`.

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

## Arm a reviewed series backlog

Prepare exact reviewed publishing drafts through the existing Day review flow. In Batch plans, select the series profile and open **Reviewed series delivery → Load prepared series drafts**. Inspect each exact video, connected account, description and saved release/dispatch times. Select the drafts, explicitly authorize them, optionally confirm future-public YouTube scheduling, then choose **Arm selected reviewed drafts**. Saved metadata is submitted by the existing publisher at its deadline; no writer call runs on that tick. Stale identity, expired timing or a wrong profile refuses the entire selection. Instagram drafts remain disabled while parked. Use Publishing to change details/deadlines or return an unsubmitted draft to manual dispatch. New unseen episodes still require their own exact review and authorization.


The **Music and voices** link opens the existing Media tools page, including track selection/playback, audio upload and configured voice previews. These are shared with Studio; returning to Studio retains selections. Save a series or episode default explicitly in Batch plans after listening. Choose **Hindi Kahani samples** for the canonical Hindi narrator voices; these use local Kokoro models and Hindi sample text. Profile and episode voice choices follow their pipeline. Kahani retains an explicit catalogue track, silence, or the existing synthesized default through the shared production spine. Its saved catalogue checksum is checked before use and after decoding; a changed or missing explicit file fails visibly.

## Recover missed production dates

In **Batch plans → Overnight production**, enable **Resume missed production days after downtime** to resume the oldest saved production date one scheduler cycle at a time. Changing this choice without changing the time/zone/offset preserves the existing due date. When off, the last submission reports which dates were skipped; review and reschedule those episodes explicitly. This controls generation submission only. Existing script, final-artifact and exact-post reviews remain required; already armed publishing is controlled separately in Publishing.

## Prepare approved drafts automatically

Select **Prepare a publishing draft after exact video approval** in the profile or pending episode editor. After exact Day-review approval and disclosure choice, the existing publisher worker prepares a local draft with the saved destinations and description. Day review shows pending, prepared or an attention reason. Open Publishing to edit the description, review the exact post and choose manual submission or an automatic deadline. A missed description edit uses the saved reviewed text at an armed deadline. Preparation itself never arms or submits a post.

New profile forms visibly choose **YouTube only** from an existing account group; older saved profiles retain all their destinations until changed. For pending episodes, the editor can explicitly select a subset of their already saved connections. This can exclude parked Instagram without retargeting accounts or changing prior episode revisions.
