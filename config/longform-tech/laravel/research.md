# Research: "Laravel didn't leave PHP: why it added Go and Rust" (8 Dec 2026)

Every number and quote on screen comes from this file. Read on 8 Dec 2026.

## Primary sources (Laravel)
- **laravel.com/go** (launch page, Dec 2): "If you write PHP, nothing changes. Laravel PHP is fully maintained and supported." Built on Go's standard `net/http` and goroutines, with no third-party web framework. MIT licence. `laravel new example-app --go`.
- **laravel.com/go/docs/installation** (docs 0.x, beta):
  - Go 1.27 or later, Node.js LTS and Git.
  - Install with `curl -fsSL https://laravel.com/install.sh | sh`, then `laravel new`, `laravel migrate`, `laravel dev`.
  - The default database is PostgreSQL; the dev server runs at http://127.0.0.1:8000.
  - Defaults: Inertia, React, TypeScript, Tailwind. The app is an `http.Handler`.
- **"Introducing Laravel Rust"**, Taylor Otwell, laravel.com/blog, Dec 1 2026:
  - First beta. Built on Axum and Tokio, fully async.
  - Models are `#[model]` structs. Columns, relationships, validated input and authorization are checked at compile time.
  - Ships with agent skills.
  - Quote used: "humans will increasingly neither write nor manually read application code at scale. In that world, strong guardrails, strict compilers, and batteries-included conventions matter more than ever."
  - "not a blind port of Laravel to Rust. It is Laravel reimagined in idiomatic Rust."
- **"Laravel Rust benchmark"**, Sam Rose (Staff Developer Educator at Laravel), laravel.com/blog, Dec 1 2026 (Laravel Go added Dec 3):
  - k6 ramp from 1 to 2,000 RPS over 20 minutes. The score is the best 10-second window with no HTTP failures. A Pro 4 GiB instance with 1 CPU each.
  - Data: MySQL with 200 chirps and 10 authors; the endpoints are list (80%) and single (20%).
  - Peak RPS: Laravel Rust 1,774 · Rocket 1,623 · Beego 1,596 · Laravel Go 1,294 · Rails 253 · Django 183 · Laravel PHP 97.
  - RAM during the ramp: Rust 179M, Go 380M, PHP 481M.
  - At a steady 50 RPS, peak CPU was Laravel Rust 4.2%, Laravel Go 7.2% and Laravel PHP 52.4%. The post says: "Latency is comparable for all of the frameworks under manageable load, the key difference is CPU use."
  - Cold builds on Cloud: PHP 27 s, Go 1 m 4 s, Rust 3 m 1 s.
  - Median wake from sleep: Rust 154 ms, Go 184 ms, PHP 712 ms.
  - Caveats stated in the post: intentionally simple apps, a small dataset, and Laravel's own platform.

## Secondary (videos; quotes marked "paraphrased" on screen)
- ForrestKnight, "So Laravel is a Rust Framework Now... and a Go Framework" (87k views).
  - Rust repo: 2,369 commits, first on Oct 5. Amp authored about 1,800, Taylor 555, and Taylor co-authored most agent commits.
  - Go: first commit Nov 9, 23 days to launch, 1,463 commits, 86% by the agent.
  - Shows Taylor's clips from the launch video: "This isn't a port… every API, every name, every decision I went through by hand".
  - Shows the Laravel Podcast clip: "I do not think that the wind is in the sails of mass adoption of net new PHP applications". Startups say they "can't use PHP", and the CTO decides.
  - From the Go launch post: "Rust and Go were the two that came to mind. Both are extremely fast, type-safe compiled languages."
  - From the Rust post: agents "have built and torn down 100 plus full applications", "often had five plus apps being built while I slept".
- Better Stack, "Laravel Rust Has Landed" (97k views):
  - Amp 1,800 vs Taylor 553 commits.
  - No Blade; migrations are forward-only at beta.
  - The input struct blocks extra fields such as is_admin.
  - Stable expected in about 6–8 weeks.
- Laravel Daily, Laravel Go video:
  - A 1,000-URL uptime check. Go was not much faster than PHP with an HTTP pool, but used much less memory and CPU.
  - Suggests a hybrid: PHP web layer plus Go/Rust services.
  - Default DB Postgres.
  - Taylor says it is not entering maintenance mode (also in Maximilian's video).
- Maximilian Schwarzmüller, "It's not for you!": a framework built for agents. The point that "batteries included + maintained + beautiful code" was Laravel's appeal.

## What competitors did (structure notes)
- Everyone leads with the 18× number, then says "but speed wasn't the reason".
- Best performers (Laravel's own video at 213k, ForrestKnight at 87k) explain the **why** (AI agents, compilers, wind at its back) and the **how** (agents, 2 months, 100+ apps).
- Better Stack wins with brevity and side-by-side code (PHP vs Rust model).
- Gap nobody covered fully, and which we cover: why PHP lost new projects, why people stayed, framework fatigue, MERN/Next.js comparison, why not Python/Java, and practical advice for PHP developers.

## Our analysis (said on screen as analysis, not an official statement)
- Why not Python or Java: Python is dynamic like PHP and slow on this test, and Django already fills the slot. Java has Spring Boot.
