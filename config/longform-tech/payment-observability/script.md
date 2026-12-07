# ProtoTech — "Following One Payment Across Every Service"

Status: **DRAFT script, not approved.** English, 16:9 long form, Google Chirp 3 HD narration.
Narration: 71 beats, 2,440 words, 14,295 characters → about 16–17 min with pauses (narration alone ≈ 15.7 min at the ~155 wpm measured for Chirp on the tech Short; runtime is confirmed only after synthesis). Chapter times below are estimates.

## Packaging (working)
- **Title (selected):** Your Payment Failed. Your Money Didn't. (How Engineers Trace It)
- Alternates: "Following One Payment Through 8 Services" · "Why Every Dashboard Was Green While Payments Failed" ·
  "Distributed Tracing Explained With One Failed Payment" · "Observability Explained: Metrics, Traces, Logs and OpenTelemetry"
- **Thumbnail text (≤3 words):** "PAID… OR FAILED?" over a phone showing a red ✕ beside a bank SMS "Debited ₹4,999".
- **Hook (selected, hookscore 61 WORKABLE, formula "The Clock"):** line B01 below.
  Runner-up (57): "Your money left your account, the app said payment failed, and you lose a customer every time nobody can explain why. Here is how you trace it."
  12 candidates scored; all are in `hooks.txt` plus the session log.

## Story spine (why people keep watching)
One fictional payment (₹4,999, order #A-1042) is the thread from the first second to the last. The hook asks a question the viewer cannot close —
*how can the money leave while the app says failed?* — and every chapter adds one tool that gets us closer. The answer lands in Chapter 10:
the bank **approved** the charge after our adapter had already **timed out**, so we told the customer "failed" for a payment that succeeded.
Observability finds it; idempotency and reconciliation fix it. Each chapter ends on an open question that the next chapter answers (open loops).

The scenario, company and numbers in the story are illustrative (said on screen once: "Illustrative system"). Technical facts are sourced (see bottom).

## Notation
- `VO:` narration exactly as voiced. `[pause]` / `[pause short]` / `[pause long]` are Chirp 3 HD pause markups (to be checked against the API before synthesis; stripped otherwise).
- `SCREEN:` what is on screen (animated 16:9 scene). `ART:` a Codex-drawn picture. `SFX:` one cue, quiet, caused by something on screen (SFX budget below).
- `DELIVERY:` pace/energy for that beat (speaking rate per chunk; Chirp has no emotion tags, so energy comes from sentence shape, pauses and pace).

---

## Chapter 0 — Cold open (0:00–0:50)

**B01** VO: Your money left your account, the app said payment failed, and 8 services touched it in 4 seconds. You lose the customer unless you can say which one broke it.
SCREEN: Black. A phone slides up. Spinner… red ✕ "Payment failed". A beat later an SMS drops in from the top: "₹4,999 debited". Freeze.
SFX: soft UI tap on "Pay"; low error blip on ✕; SMS ding (the only bright sound in the open).
DELIVERY: calm, close, slightly slow. `[pause short]` after "failed".

**B02** VO: [pause] From the customer's side, that's one button. [pause short] From where an engineer sits, it's a request that crossed three network boundaries, hit a message broker, called a bank you don't control, and died somewhere in the middle.
SCREEN: Camera pulls back *through* the phone screen into a dark map: eight service nodes light up one by one along a path; a broker cylinder; a bank building outside a dashed "our system" boundary.
SFX: a single soft whoosh on the pull-back.

**B03** VO: And here's the uncomfortable part. [pause short] You don't have too little data. You have too much. Millions of log lines, thousands of graphs, and nothing that connects them.
SCREEN: Text streams of logs flood every node until the map is buried in noise; then everything freezes and desaturates.

**B04** VO: In this video, we'll follow this one payment, order A-1042, across every service. By the end you'll know exactly where it broke, why every dashboard stayed green, and the four tools that turn a mystery like this into a story you can read in under a minute.
SCREEN: A single glowing dot (our payment) separates from the noise. Title card: **FOLLOWING ONE PAYMENT** · chapter list ticks in (Signals · Traces · Async · Metrics · Logs · Collector · The answer).
DELIVERY: lift energy; this is the promise.

---

## Chapter 1 — The journey of one payment (0:50–2:20)

**B05** VO: Let's meet the system. It's an illustrative payments platform, but every real one looks roughly like this.
SCREEN: Corner tag "Illustrative system". Architecture diagram draws itself left to right.

**B06** VO: The merchant's checkout calls our API gateway. The gateway hands the request to the payment service, which owns the payment from start to finish.
SCREEN: Packet travels Merchant → Gateway → Payment Service; each node labels on arrival.

**B07** VO: The payment service asks the risk service a simple question: should we even try this? [pause short] If risk says yes, the payment router picks which bank to send it to, and the bank adapter talks to that bank over the internet.
SCREEN: Branch to Risk (green check), then Router → Bank Adapter → external Bank (outside the dashed boundary, colored differently).

**B08** VO: When the bank answers, the ledger service records the money movement, because in payments, if it isn't in the ledger, it didn't happen.
SCREEN: Ledger node writes a row: `A-1042 | ₹4,999 | …` (status cell blank, blinking — a visual open loop).

**B09** VO: Finally the payment service publishes an event, payment completed, onto a message broker. A notification worker picks it up, maybe seconds later, maybe minutes later, and sends the receipt.
SCREEN: Event envelope drops into broker; time skips "+ 40 s"; worker lifts it; an email icon flies out.
SFX: soft "drop" when the envelope lands in the broker.

**B10** VO: Count them. [pause short] Gateway, payment, risk, router, bank adapter, ledger, broker, notification worker. Eight boxes. Each one is a separate process. Each can run as several copies. And each one can fail on its own.
SCREEN: Nodes count up 1→8 with a tick each; then each node splits into 3 replicas.
SFX: eight very quiet ticks (counted), panned left→right.

**B11** VO: To the customer, this was one transaction. To us, it's a distributed workflow with eight places to fail. [pause] So when order A-1042 says "failed", where do you even start?
SCREEN: All eight nodes pulse amber with "?" badges.
DELIVERY: end on the question; slight slow-down.

---

## Chapter 2 — Why logs alone don't save you (2:20–3:50)

**B12** VO: Here's what most teams have on day one. The gateway records: POST slash api slash payments, four thousand milliseconds. [pause short] That's it. That's the whole clue.
SCREEN: One terminal line, monospace, huge: `POST /api/payments  4000ms`.

**B13** VO: So you go digging. You search the gateway logs, then the payment service logs, then the bank adapter logs, except the bank adapter runs on three machines, and in that same minute, tens of thousands of other payments went through.
SCREEN: Three terminal windows tile in; each scrolls faster and faster; a counter in the corner spins up.

**B14** VO: Now you're lining up timestamps from different machines and hoping their clocks agree. They usually don't, not to the millisecond.
SCREEN: Two log lines from different hosts; their timestamps slide past each other; a "clock skew" bracket appears between them.

**B15** VO: What you actually need is this. [pause short] A breakdown of the four seconds. Gateway, 20 milliseconds. Payment service, 40. Risk, 30. Router, 15. Ledger, 45. [pause short] And the bank adapter: three thousand eight hundred.
SCREEN: Horizontal bars grow one by one; the last bar shoots across the screen in red. Label: "← here's your problem".
SFX: a low, short "thud" exactly when the red bar stops (the only impact in this chapter).
DELIVERY: list items quick and even; slow down and drop pitch on "three thousand eight hundred".

**B16** VO: The data to build this existed the whole time. Every service knew its own piece. [pause short] What was missing wasn't data. It was the thread that ties the pieces together.
SCREEN: Eight puzzle pieces float, unconnected; a thin glowing thread tries to pass through them and stops.

---

## Chapter 3 — Three signals, three different jobs (3:50–5:30)

**B17** VO: Observability gives you three kinds of signal, and the mistake I see most often is treating them as interchangeable. They aren't. Think of them as three people on an investigation.
SCREEN: Three character cards slide in (ART: a smoke alarm, a map with a route drawn, a notebook of witness statements).

**B18** VO: Metrics are the alarm. Numbers, aggregated over time. Success rate. Failure rate. Ninety-fifth percentile latency. Errors per bank. They're cheap, they're fast, and they're perfect for waking someone up. [pause short] But a metric can tell you that payments are failing. It can't tell you which payment, or why.
SCREEN: A success-rate line drops; an alert bell icon rings.
SFX: alert chime, short and soft (reused later only once, in Chapter 10).

**B19** VO: Traces are the map. A trace is the complete journey of one request, broken into steps. It's what turns "the payment was slow" into "the bank adapter took 3.8 seconds".
SCREEN: The bar breakdown from B15 morphs into a waterfall with one row per service.

**B20** VO: Logs are the witness statements. The exact error, the exact state, at the exact moment. On their own, they're a pile of testimony. Next to a failing step in a trace, they tell you why it failed.
SCREEN: A log line pins itself to the red bar of the waterfall with a paperclip motion.

**B21** VO: Alarm, map, witnesses. [pause short] Lose any one of them and you're blind in one direction. But the real power isn't having all three. [pause short] It's being able to jump from one to the other for the same payment. Hold that thought, because that jump is what solves our case.
SCREEN: Three cards line up; arrows cycle between them; the A-1042 dot sits in the centre.
DELIVERY: plant the open loop clearly.

---

## Chapter 4 — Traces: how one payment becomes one story (5:30–8:00)

**B22** VO: Let's build a trace. Every service does a piece of work, and records it as a span: a name, a start time, an end time, a few labels, and whether it succeeded.
SCREEN: One span assembles itself like a card: `name: bank.authorize · start · end · attributes · status`.

**B23** VO: Spans nest. The gateway's span is the parent. The payment service's span is its child. Risk, router, the bank adapter, the ledger, all children or grandchildren. Stack them on a timeline and you get the waterfall.
SCREEN: Spans drop into a tree, then the tree flattens into a waterfall view (classic trace UI look, original design).

**B24** VO: Now the hard part. [pause short] These spans are created on different machines, by different processes, maybe in different programming languages. How does the bank adapter know its span belongs to the same payment that the gateway started?
SCREEN: Two machines far apart; each holding a span; a question mark between them.

**B25** VO: It's told. Every time one service calls the next, it passes the trace context along in a header. The standard most systems use today is W3C Trace Context, and the header is called traceparent.
SCREEN: An HTTP request envelope opens; header lines appear; `traceparent:` highlights.

**B26** VO: It looks like noise, but it's four fields separated by dashes. A version. A thirty-two character trace ID, the same on every hop for this payment. The sixteen character ID of the span that made this call. And flags, including whether this trace is being recorded.
SCREEN: `00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01` — each field lifts out and labels itself in turn (version · trace-id · parent-id · flags).
SFX: four tiny clicks, one per field.
DELIVERY: slow, teacherly; `[pause short]` between fields.

**B27** VO: The receiving service reads that header, creates its own span as a child of the caller, and passes a new traceparent forward, same trace ID, new parent. Hop after hop, the thread survives.
SCREEN: The envelope travels service to service; the trace-id stays fixed (same colour), the parent-id segment changes colour at each hop.

**B28** VO: Break it once, [pause short] one service that forgets to forward the header, and the trace snaps. Everything after that point becomes an orphan: real spans, with no parent, that no one will ever find next to the rest of the payment.
SCREEN: At the Router, the header is dropped; the waterfall tears in two; the lower half drifts away and greys out.
SFX: a dry paper-tear, quiet.

**B29** VO: The good news: you rarely write this by hand. OpenTelemetry's instrumentation libraries do the reading and writing of these headers for common HTTP and gRPC clients and servers. Your job is to make sure every hop is instrumented, including the odd ones.
SCREEN: OpenTelemetry-style plug icons (generic, no logo) snap onto each service; the torn trace re-joins.

**B30** VO: And there's one hop that is very odd indeed.
SCREEN: Camera drifts toward the broker, which pulses.
DELIVERY: short, low; chapter cliffhanger.

---

## Chapter 5 — The async gap (8:00–9:20)

**B31** VO: After the ledger write, the payment service drops a payment completed event onto the broker, and moves on. The HTTP request finishes. The customer's screen updates. The trace, as far as HTTP knows, is over.
SCREEN: The waterfall closes with a "request finished" line; the broker is still holding an envelope.

**B32** VO: Forty seconds later, the notification worker picks up that event and tries to send a receipt. [pause short] If that work isn't connected to the payment, it's invisible. Receipts could be failing for an hour and your traces would look perfect.
SCREEN: Worker lights up in an empty space, disconnected; a red ✕ on the email; the main waterfall above stays all green.

**B33** VO: The fix is the same idea, carried through a different pipe. When you publish, you take the current trace context and put it inside the message headers. When you consume, you take it back out, and start a consumer span that points back to the producer.
SCREEN: Split screen. Left "Publish": 1 read context → 2 inject into message headers → 3 publish. Right "Consume": 1 extract → 2 start consumer span linked to producer → 3 process. Each step ticks in.

**B34** VO: Now one trace covers the whole lifecycle: request, risk check, bank call, ledger write, event published, event consumed, receipt sent. From the first byte at the gateway to the email in the customer's inbox.
SCREEN: The full trace extends with a dotted "link" bridge across the time gap to the worker's spans.
SFX: a soft rising tone as the bridge connects (one of two "reward" sounds in the film).

**B35** VO: So now we can see the path. But we still haven't seen the alarm. How did anyone know something was wrong in the first place?
SCREEN: Pull back to the dashboard wall, all green.

---

## Chapter 6 — Metrics, and the label that can take you down (9:20–10:50)

**B36** VO: Metrics are counters and measurements rolled up over time. And they come with labels, so you can slice them. Payments total, with status failed, currency INR, provider bank A.
SCREEN: Code card: `payments_total{status="failed", currency="INR", provider="bank_a"}` — labels highlight one by one.

**B37** VO: Here's the trap. [pause short] It feels helpful to add the payment ID as a label. Or the trace ID. Or the merchant ID. Then you could find any payment straight from the metric, right?
SCREEN: The same code card gains `payment_id="pay_123", trace_id="…", merchant_id="…"`; the text glows suspiciously.

**B38** VO: Every unique combination of label values becomes its own time series. Payment IDs never repeat, so every payment creates a new series. Millions of them. Your metrics system has to keep all of them in memory and on disk, and it will slow down, cost a fortune, or fall over.
SCREEN: One line on a chart multiplies into 10, 100, 10,000 lines until the chart is solid colour; the database icon cracks.
SFX: rising granular "fizz" that cuts to silence when the icon cracks.

**B39** VO: The rule is simple. [pause short] If a value can grow without a ceiling, it doesn't belong on a metric label. Status, currency, provider, risk decision: bounded, fine. Payment IDs and trace IDs go into traces and logs.
SCREEN: Two buckets: "Bounded → metric labels" and "Unbounded → traces & logs"; tags fly into the right bucket.

**B40** VO: And if you want to jump from a spike on a latency chart to one real example payment, many metric systems support exemplars: a sampled trace ID attached to a data point, not to the label set. The chart stays cheap, and it still has a door into a real trace.
SCREEN: Latency histogram with a single diamond marker on the spike; clicking it opens the waterfall of one request.

**B41** VO: For a payments platform, the metrics that matter are business metrics as much as machine metrics: throughput, success rate, latency per provider, provider error rates, risk rejection rate, ledger write failures, and the depth of the event queue.
SCREEN: Dashboard tiles build in a grid with those seven names (no fake values: tiles show sparkline shapes only).

**B42** VO: Because here's a dashboard I've seen far too often. [pause short] CPU, normal. Memory, normal. HTTP two hundreds, normal. [pause] Payment success rate: twelve percent.
SCREEN: Four tiles flip green, green, green… the fourth flips red "12%". Corner tag "illustrative".
SFX: three soft confirmation ticks, then a low, dry thud on the red tile.
DELIVERY: deadpan list, then a long pause before the last line.

**B43** VO: Infrastructure metrics tell you the process is alive. Business metrics tell you the product is working. [pause short] On the night of A-1042, only one of those was paging anyone.
SCREEN: Two meters side by side: "process alive ✓", "product working ✕".

---

## Chapter 7 — Logs that answer questions (10:50–12:10)

**B44** VO: The alarm fired. Now we need witnesses. And this is the cheapest, biggest upgrade most teams can make. [pause short] Look at this log line.
SCREEN: Plain text: `Payment failed for pay_123 because bank request failed`.

**B45** VO: Readable. Useless at scale. Now the same event as structured data: level error, service bank adapter, message bank authorization failed, and then the fields that matter. Trace ID. Span ID. Payment ID. Bank. Error code.
SCREEN: The sentence breaks apart and reassembles as a JSON card, keys appearing one by one; `trace_id` glows.

**B46** VO: The point isn't that it's prettier. The point is that you can query it. Every field becomes something you can filter on, across every service, in one search.
SCREEN: A search bar types `trace_id = "4bf92f35…"`; log lines from five different services stack up under it, ordered by time.

**B47** VO: So the investigation becomes a sequence, not a hunt. The alert fires. The dashboard shows failures concentrated on one bank. You open one failed trace. You copy its trace ID into the log search. [pause short] And every line, from every service that touched that payment, comes back.
SCREEN: Five numbered steps chain across the screen as icons: bell → chart → waterfall → copy ID → log list.
SFX: one soft click per step (5), very low in the mix.

**B48** VO: Two habits make this work. First, every service writes the active trace ID into every log line, automatically, through the logging library, not by hand. Second, everyone uses the same field names. If one team writes payment underscore id, another writes paymentId and a third writes transaction id, you'll pay for that inconsistency at three in the morning.
SCREEN: Three log cards with mismatched keys; they snap into one agreed key `payment_id`.

---

## Chapter 8 — What a span should say, and what it must never say (12:10–13:30)

**B49** VO: Good span attributes make a trace readable at a glance: payment ID, amount, currency, status, risk decision, bank name, the provider's response code.
SCREEN: A span card fills with those attributes (values clearly fake: `pay_123`).

**B50** VO: And some things must never go in there. Card numbers. CVV. Full account numbers. Auth tokens. Raw provider payloads.
SCREEN: Red-stamped list; each item slides into a shredder.
SFX: a short shredder "zip" — once, for the whole list.

**B51** VO: Telemetry is read by lots of engineers and kept for weeks. If you're careless, your tracing backend quietly becomes a second database of card data. For card payments, the PCI DSS standard doesn't allow sensitive authentication data like the CVV to be stored after authorization, and that includes your logs. Treat telemetry like any other production data store.
SCREEN: A tracing database icon with a padlock; a small source line on screen: "PCI DSS — sensitive authentication data must not be stored after authorization".

**B52** VO: Second rule: not everything that says "no" is an error. [pause short] When the risk engine rejects a payment, it did its job. The span succeeded. The outcome was "rejected".
SCREEN: Risk span stays green with a label `risk.decision = rejected`.

**B53** VO: Compare that with a bank adapter that crashes because the bank sent back a response it couldn't parse. That's a real error. Mark the span as an error and record the exception.
SCREEN: Bank adapter span turns red with an exception card attached.

**B54** VO: Why does this matter? Because if every business decline counts as an error, your error rate is permanently high, alerts fire all day, and people learn to ignore them. Then, when something really breaks, nobody looks.
SCREEN: A pager buzzes again and again; a hand slides it into a drawer; a real red alert flashes unseen.
DELIVERY: slightly wry.

---

## Chapter 9 — The collector, and the trace you threw away (13:30–15:00)

**B55** VO: Now, where does all of this go? You could make every service talk directly to your metrics database, your trace store, and your log store. Then every service carries addresses, credentials, retry rules and sampling rules for every backend.
SCREEN: Eight services with tangled lines to three backends — a hairball.

**B56** VO: OpenTelemetry offers a cleaner shape: a collector in the middle. Each service knows one thing, where the collector is. The collector batches, retries, filters and routes: metrics to Prometheus, traces to a trace store like Tempo or Jaeger, logs to something like Loki, and Grafana on top to look across all three.
SCREEN: The hairball untangles into a fan-in → collector → fan-out diagram; backends labelled as text, no logos.
SFX: soft whoosh as lines straighten.

**B57** VO: Want to change vendors later? You change collector configuration, not application code. And the collector is a great place to scrub sensitive fields before they're stored anywhere.
SCREEN: Collector config panel swaps a backend; a filter stage masks `card_number`.

**B58** VO: One more problem lives here. At scale, you can't afford to keep every trace. So you sample. [pause short] The simple way decides at the start of the request: keep one in a hundred, say. Cheap. But think about what that means.
SCREEN: A stream of requests; a gate at the entrance lets 1 of 100 through.

**B59** VO: Our failed payment is a rare one. Decide at the start, and there's a good chance you threw away the exact trace you now need.
SCREEN: The A-1042 dot gets dropped at the gate and falls away.
DELIVERY: pause before and after; this is the twist of the chapter.

**B60** VO: Tail-based sampling waits until a trace is finished and then decides: keep every error, keep every slow one, keep a small sample of the healthy rest. It costs memory and a few seconds of delay in the collector, but for payments, it's usually worth it.
SCREEN: Requests pass into a holding area; at the end, red and slow ones are kept (glow), most green ones fade out.

---

## Chapter 10 — Solving A-1042 (15:00–17:00)

**B61** VO: So let's go back to that night, with everything in place. [pause short] An alert fires: payment success rate is falling.
SCREEN: Back to the phone from B01, then cut to the dashboard: success-rate line bending down.
SFX: the alert chime from B18 (second and last use).

**B62** VO: The dashboard shows the failures are concentrated on one bank. Every other bank is fine. Our own services look normal.
SCREEN: Per-bank tiles: bank A red, bank B green; service tiles green.

**B63** VO: We open the trace for A-1042. [pause short] Gateway, fine. Payment service, fine. Risk, approved. Router, picked bank A. Bank adapter: three thousand milliseconds, then a timeout error. The payment service marked the payment failed. Nothing was written to the ledger.
SCREEN: The waterfall from Chapter 4, now complete; bank span ends exactly at a dashed "3.0 s client timeout" line in red.

**B64** VO: Then we search the logs by that trace ID. And there's a line from the bank adapter's callback handler, a few hundred milliseconds later: bank A approved the authorization for A-1042.
SCREEN: Log search with the trace ID; the last line highlights: `bank callback: authorization approved` (timestamp after the timeout line).
SFX: none. Silence under this line.
DELIVERY: slow. `[pause long]` after it.

**B65** VO: That's the whole mystery. [pause short] The bank said yes. It just said yes after we had stopped listening. Our adapter gave up at three seconds, we told the customer the payment failed, and the bank took the money.
SCREEN: Two timelines: "our side" stops at 3.0 s with ✕; "bank side" continues to ✓ at 3.4 s. The SMS from B01 reappears exactly where the bank's ✓ lands.
SFX: the SMS ding from B01, once (callback to the cold open).

**B66** VO: A timeout doesn't mean failed. It means unknown. [pause short] And payments systems need a state for unknown.
SCREEN: Three status chips: SUCCEEDED · FAILED · **UNKNOWN** (the third one lands with weight).

**B67** VO: Observability found the problem. It doesn't fix it. The fixes are payment engineering: an idempotency key on every bank request, so a retry can never charge twice; a pending state instead of failed when the bank's answer is unknown; and reconciliation that matches our ledger against the bank's records and settles every unknown, either by completing the order or by refunding the money.
SCREEN: Three cards: "Idempotency key", "Pending, not failed", "Reconciliation" — each with a tiny animation (same key reused → one charge; status chip turns amber; two ledgers matched line by line).

**B68** VO: Without the trace, this incident is "payments are flaky with bank A". With it, it's one sentence: our timeout is shorter than bank A's response time, and we treat unknown as failed. That's a ticket an engineer can close in a day.
SCREEN: Incident note card, two lines, typed out.

---

## Chapter 11 — Close (17:00–17:40)

**B69** VO: Here's what to keep. [pause short] Metrics tell you something is wrong. Traces tell you where. Logs tell you why. And trace context, carried across every HTTP call, every message and every worker, is what lets you walk between them for one payment.
SCREEN: The three cards from Chapter 3 return; the A-1042 thread runs through all of them.

**B70** VO: Observability won't make your system correct. You still need idempotency, reconciliation, audit trails and careful compliance. What it gives you is the time between "something is wrong" and "we know exactly what, and where", and in payments, that time is money, literally.
SCREEN: A stopwatch whose arc shortens (no digits: no invented numbers).

**B71** VO: If this made distributed tracing click, subscribe to ProtoTech. Next, we'll take this same payment and break it on purpose: retries, duplicate charges, and how idempotency keys actually work.
SCREEN: End card: ProtoTech; next-video tile "Idempotency: the key that stops double charges" (only if that video exists by publish time; otherwise a generic subscribe card).
DELIVERY: warm, one ask only.

---

## Sound plan (the documented lessons applied)
- **SFX budget: modest and caused.** About 25 cues in ~17 minutes, each tied to a visible event (tap, SMS, thud on a red bar, tear, shred). No whoosh on every cut (rejected in Kahani/Shorts review: "modesty is gold").
- **Two motifs carry meaning:** the alert chime (B18, B61) and the SMS ding (B01, B65). Their return is the payoff, so they're used nowhere else.
- **Silence is a cue:** under B64–B65 the music drops out.
- **Music:** one calm, low-tempo licensed bed, carved and ducked under the voice by the shared spine (`media/mix`), one lift at Chapter 10. Track must have licence evidence before use.
- **Voice "aliveness":** Chirp 3 HD has no emotion tags, so variety comes from writing (short/long sentence rhythm, direct questions), pause markup, and per-chapter speaking rate (0.95× for explanations like B26, 1.05× for lists like B15/B41). No `[whisper]` effects (rejected 9 Nov).
- **Loudness:** master to −14 LUFS integrated for long form, true peak ≤ −1.5 dBTP, measured on the encoded file.

## Visual plan (summary)
- 16:9, 1920×1080, 30 fps; ProtoTech brand + topic tag top-left (same system as the tech Shorts: dark background, one accent colour).
- Mostly *animated diagrams* (service map, waterfall, header anatomy, buckets, collector fan-in/out, timelines) rendered by the browser scene engine; Codex pictures only for the few illustrative scenes (smoke alarm / map / notebook cards, phone hero, ledger, hairball) and the thumbnail.
- No invented screenshots of real products; generic UIs only; no vendor logos.
- Change the composition at least every ~8–12 s; one diagram per idea.

## Sources for factual claims
- W3C Trace Context Level 1 (traceparent: version, 32-hex trace-id, 16-hex parent-id, flags): https://www.w3.org/TR/trace-context-1/
- OpenTelemetry formed by merging OpenTracing and OpenCensus (2019), CNCF project: https://www.cncf.io/blog/2019/05/21/a-brief-history-of-opentelemetry-so-far/
- PCI DSS: sensitive authentication data (CVV) may not be stored after authorization: https://www.pcisecuritystandards.org/faqs/1280/
- Exemplars, label cardinality: Prometheus docs (to link-check before publish): https://prometheus.io/docs/practices/naming/#labels
- Tail sampling processor (OpenTelemetry Collector contrib) (link-check before publish).
- Reference studied for structure only (no wording copied): "Observability Crash Course" by System Design Lab (one request followed through the whole video, callback ending).
