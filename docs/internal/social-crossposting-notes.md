# Cross-posting notes (27 Nov 2026): why a big multi-platform build was dropped

Status: **research only, nothing built.** The branch `feat/social-crosspost` (a full plan) and a Postiz trial were
dropped by the operator on 28 Nov. This note keeps what was found so the question need not be researched again.

## Goal that started it

One Sunday session: hand TubeForge a week of posts (reels, videos, images) with target times; it drafts them per
platform and schedules them on a calendar; the operator reviews and clicks once per post. Platforms: YouTube,
Instagram, Facebook, Threads, X, Snapchat.

## Why it was dropped (operator's reasons)

| Platform | Situation |
|---|---|
| **Instagram, Facebook, Threads** | Already linked to each other in Instagram's own settings: a Reel posted to Instagram can be shared to Facebook and Threads from there, so TubeForge does not need its own Facebook and Threads connections. **Not verified:** whether that sharing also applies to posts made through the API (not the Instagram app). One test post would settle it. |
| **YouTube** | Already done: the connection, private upload, scheduling and fake-backed soak exist on `dev` (`docs/publishing-backend-review.md`). A real upload still needs an approved final and the operator's permission for that exact post. |
| **X** | Costs money. API posting is pay-per-use: about $0.015 per post, about $0.20 if the post has a link (secondary sources, not checked against X's own pricing page). Roughly $1 a month at 14 posts a week. The project rule is no paid external API without the operator's approval. |
| **Snapchat** | Not feasible. Posting by API needs Snap's partner (allowlist) approval, and open-source scripts are old unofficial hacks that risk an account ban. The only realistic route is a manual phone handoff (download, post, mark as posted) or a paid partner service such as Ayrshare. |

## Issues raised (kept for later)

1. **Audio.** Instagram's licensed songs (for example from a film soundtrack) are licensed for Meta apps only.
   Reusing that audio elsewhere causes problems: on YouTube a Short over 60 seconds with any Content ID claim is blocked
   worldwide (under 60 seconds the label takes the revenue); X and Snapchat have no licence for it. Meta's API leaves out
   `media_url` for videos with library music, so a post cannot be re-downloaded through the API, and files saved from
   the app can carry a watermark. **Best option found:** render one clean video (voice plus royalty-free bed) and attach
   the song only on Instagram through the Instagram **Audio API** (`GET /ig_audio`, then `audio_configuration` with
   `audio_id`, `audio_volume`, `video_volume` on the Reel). It needs the "Instagram API with Facebook Login" (a Business or
   Creator account linked to a Facebook Page); the current Instagram code uses Instagram Login, which does not support it.
   Meta offers only a subset of the app's music library, and a Reel with attached audio cannot be previewed. Where the
   song is missing, post that one by hand in the Instagram app. That a post without in-app audio loses reach is widely
   believed but not confirmed by any platform; measure it. No audio gallery or picker needs to be built.
2. **Formats.** One 1080x1920 H.264/AAC master serves every video destination, but each platform has limits:
   Facebook Reels 3-90 s (our Reference Shorts run up to 120 s, so longer ones would go as normal Page videos);
   YouTube Shorts up to 3 minutes; Instagram carousels up to 20 items; Threads text limit 500 characters.
3. **Public file links.** Instagram images and every Threads post need a publicly reachable URL for a few minutes (Meta
   fetches the file). The dashboard is loopback-only, so this would need a short-lived relay (private bucket with expiring
   links, or a tunnel exposing one signed path). Instagram Reels and Facebook Reels can upload bytes directly.
4. **Scheduling.** Facebook (`scheduled_publish_time`, 10 minutes to 29 days ahead) and YouTube (`publishAt`, only after
   Google's API audit) can hold a scheduled post themselves. Instagram, Threads and X cannot, so TubeForge would have to be
   running at the slot time.
5. **Rate limits.** Instagram 100 API posts per 24 hours, Threads 250, Facebook Reels 30.
6. **Existing work to reuse if this is reopened:** `pipeline/manual_publish.py`, `delivery_queue.py`,
   `delivery_executor.py` (container and resumable adapter protocols), `publication_schedule.py`,
   `publication_crosspost.py`, `clip_delivery.py`. Instagram publishing is frozen since 16 Nov (see `docs/HANDOFF.md`).

## An existing open-source option (not tried)

**Postiz** (github.com/gitroomhq/postiz-app, AGPL-3.0, self-hostable, about 30k stars) covers 34 platforms including
YouTube, Instagram, Facebook Pages, Threads, X and TikTok, with a calendar and a public API. Snapchat is not on its list.
Self-hosting means creating your own developer apps on Meta, Google and X (reviews can take weeks). Its audio on Reels works
only through the "Instagram (Facebook Business)" connection. It needs Postgres, Redis and Temporal. Not confirmed (its API
docs refused automated fetching): whether its API can create a scheduled multi-platform post with media in one call,
and whether Instagram/Threads media must be publicly reachable. Mixpost's free tier covers fewer networks. Reopen this by
running Postiz as a separate Docker stack and checking those points before building anything.

## Decisions that were left open

C0 reopen Instagram; C1 audio approach (above); C2 where a public media relay would live; C3 allow X's paid API with a
monthly limit (about $5 suggested) or leave X manual; C4 Facebook posts over 90 s; C5 Snapchat as a manual phone handoff;
C6 one confirmation per post versus one for a whole week.

## Sources (checked 27 Nov 2026)

- Instagram Audio API: https://developers.facebook.com/docs/instagram-platform/content-publishing/audio-api/
- Instagram content publishing: https://developers.facebook.com/docs/instagram-platform/content-publishing/
- Facebook Reels publishing: https://developers.facebook.com/docs/video-api/guides/reels-publishing
- Threads posts: https://developers.facebook.com/docs/threads/posts/
- YouTube Shorts music: https://support.google.com/youtube/answer/13486873 and https://support.google.com/youtube/answer/15424877
- X API pricing (secondary): https://opentweet.io/x-api-pricing
- Snapchat partner API (secondary): https://www.ayrshare.com/snapchat-api/
- Postiz: https://github.com/gitroomhq/postiz-app and https://docs.postiz.com/general/platforms/overview
