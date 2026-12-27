# T1: publishing setup check (26 Dec 2026)

Read-only. Nothing was uploaded or saved to the database; no secret was printed. **T1 result: not ready.** YouTube
must be reconnected and Instagram has never been connected.

## YouTube
| Check | Status | Evidence |
|---|---|---|
| OAuth client ID, secret, redirect, encryption key | VERIFIED set | web container; redirect `http://127.0.0.1:62065/oauth/youtube/callback` |
| Token refresh | **FAILED** | Google rejected the stored refresh token (tried without saving). The row still says `connected` (since 21 Nov) |
| Channel | NOT CHECKED live | stored row: "Rakesh Rawat"; a second row "Prototech" is `unconfigured` |
| Consent screen status | NOT CHECKED | console only. In Testing, refresh tokens for YouTube scopes expire in 7 days [1]; that fits the failure but does not prove it |
| Scopes | FAILED for this task | stored: `upload`, `readonly`; captions and edits need `youtube.force-ssl` (code change in T3, then reconnect) |
| Quota | NOT CHECKED (your project) | documented default: 100 `videos.insert` a day in its own bucket, 10,000 units for the rest; `thumbnails.set` 50, `videos.update` 50, `captions.insert` 400 [2][3]. TubeForge still counts 1,600 per upload: too strict, fix in T3 |
| Custom thumbnails allowed | NOT CHECKED | needs a working token and a look in Studio |
| Unlisted via API | documented OK, not tested | since 2 Nov 2026 uploads from unverified projects are no longer forced private [3]. The read-back check stays |

Thumbnail API now takes JPEG or PNG up to 50 MiB and, for Shorts, only after processing succeeds [4]. Your under-2-MB rule
stays. The current code sends the thumbnail right after upload and ignores failure: fix in T3.

## Instagram
| Check | Status | Evidence |
|---|---|---|
| App ID (numeric), secret, redirect | VERIFIED set | web container |
| Connected account | **FAILED** | both rows `unconfigured`, no stored token. The "1 authorisation" is a 5 Dec attempt that expired unused |
| Redirect URI works | **FAILED** | it is `https://localhost:62065/...` but the dashboard serves HTTP only (TLS handshake fails), so the return from Instagram cannot load |
| Redirect URI registered in the Meta app | NOT CHECKED | Meta console |
| Business or Creator account | NOT CHECKED | required [5] |
| Linked Facebook Page | not required | Instagram Login needs none [5] (only the Audio API path would) |
| Permissions | NOT CHECKED | needed: `instagram_business_basic`, `instagram_business_content_publish` [5] |
| Tester role (Development mode) | NOT CHECKED | Meta console; Meta's publishing page could not be fetched |

## What you must do
1. Google Cloud console, OAuth consent screen: tell me the publishing status. If "Testing", publish to "In production"
   (an unverified-app warning is expected for your own use), otherwise reconnect every 7 days.
2. Say which channel gets the videos: "Rakesh Rawat" or "Prototech".
3. Reconnect YouTube **after** T3 adds `force-ssl` (reconnecting now works but must be repeated).
4. Studio, Settings, Channel, Feature eligibility: check that intermediate features (custom thumbnails) are enabled.
5. Meta: **rotate the app secret you pasted in chat**, then put the new one in `.env` yourself.
6. Meta: confirm the account is Business or Creator, add it as a tester, register the redirect URI, list the permissions.
7. Decide the HTTPS callback: a small local TLS proxy on a second loopback port (my recommendation, nothing public),
   or an HTTPS tunnel or domain.

## Sources (fetched 26 Dec 2026)
1. https://developers.google.com/identity/protocols/oauth2#expiration
2. https://developers.google.com/youtube/v3/determine_quota_cost
3. https://developers.google.com/youtube/v3/revision_history (only the newest part was read)
4. https://developers.google.com/youtube/v3/docs/thumbnails/set
5. https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/
