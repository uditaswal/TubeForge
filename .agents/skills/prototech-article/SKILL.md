---
name: prototech-article
description: Author and validate an independent ProtoTech companion technical article, interactive lab configurations, quiz export, and Learn course manifest entry from an existing educational video's verified artifacts. Never dump a raw transcript or invent URLs, benchmarks, or citations.
---

# ProtoTech companion article and website bundle standard

Use this skill after a long-form ProtoTech educational video has passed its research and correctness gates (`config/longform-tech/<slug>/`). It produces an independent technical article and validated website content bundle for `prototech.co.in` (`prototech-content`) without replacing or duplicating existing GitHub project repositories.

## Authoritative contract first

1. Before generating or publishing website content, inspect the configured `prototech-content` checkout via:
   ```bash
   PYTHONPATH=src:. .venv-benchmark/bin/python scripts/website_content_cli.py contract
   ```
2. Read the repository's `AGENTS.md`, `CONTENT_PUBLISHING_GUIDE.md`, content schemas, example articles, interactive lab component registry, course manifest specification, and quiz specification whenever present.
3. If `prototech-content` is not yet cloned or verified, generate and validate locally using the provisional contract and keep remote publishing disabled (`website.publishing_enabled=false`). Never invent incompatible schemas or push unverified output.

## Independent article craft rules

Write for a reader who has **not** watched the video. Do not publish a cleaned-up transcript or include `@code`/`@arch`/`[pause]` markers.

Include, where genuinely useful for the topic:
- Clear first-principles explanation of the subject and why it fails in production
- Prerequisite knowledge
- Practical examples and concrete analogies grounded in the episode's verified figures
- Technical diagrams (Mermaid or clean ASCII architecture/sequence diagrams — never raw HTML, HTML comments, `<script>`, `<iframe>`, or MDX expressions/imports)
- Verified runnable code snippets matching `proofs.py` or the companion GitHub repo
- Engineering trade-offs, common mistakes, and real-world applications
- Embedded interactive labs placed immediately after the conceptual section they reinforce using `prototech-content` leaf directives on their own line: `::lab{id="<lab_id>"}` and `::quiz{id="<quiz_id>"}` (zero raw HTML)
- Practice questions with accurate explanations (reusing `quizzes.json`)
- References and original sources from `research.md` (never fabricate citations, benchmarks, video URLs, or GitHub paths)
- Links to related ProtoTech articles and the companion GitHub project folder

Style guardrails:
- Match the video's language unless the `prototech-content` contract specifies otherwise.
- No artificial word count — write the length required to explain the subject thoroughly.
- Zero AI filler ("in today's fast-paced world", "let's dive in", "game-changer", "buckle up"), zero clickbait headings, zero repetitive summaries.

## Interactive labs and component requests

- Never create a separate standalone Labs catalog page; labs live inside companion articles.
- Reuse existing labs and source code from the companion GitHub repository (`pulsepay-sysdesign`, `cartpulse-dsa`, etc.).
- Emit validated JSON configs under `labs/<lab_id>.json` referencing a `component_id`.
- When a required interactive component is not yet supported in the verified `prototech-content` registry:
  - Keep the working GitHub lab link in the article and lab config.
  - Emit a structured pending component request under `component-requests/req-<component_id>.json` specifying inputs, controls, algorithm, expected outputs, and educational objective.
  - Keep the article publishable without waiting for the new component.

## Lifecycle and verification

1. Save the authored Markdown article as `config/longform-tech/<slug>/article.md` (or pass `--article-file`).
2. Export and validate locally:
   ```bash
   PYTHONPATH=src:. .venv-benchmark/bin/python scripts/website_content_cli.py generate --config config/longform-tech/<slug> --work data/longform-tech/<slug>
   PYTHONPATH=src:. .venv-benchmark/bin/python scripts/website_content_cli.py preview <slug>
   PYTHONPATH=src:. .venv-benchmark/bin/python scripts/website_content_cli.py dry-run <slug>
   ```
3. Attach `website_article`, `website_bundle`, and updated `description` (with the companion article and GitHub links) to the job in **Generations** via `scripts/attach_generation_files.py`.
4. Add the companion article link to the episode's companion GitHub repository without duplicating or deleting existing source code, labs, or quizzes.
5. Wait for a real uploaded YouTube video ID (`attach-youtube --video-id <id>`) before non-draft website publishing. Never trigger Cloudflare builds or modify website CI/CD workflows.

Provenance: Original TubeForge skill (PolyForm Noncommercial 1.0.0); aligns with `docs/prototech-website-content.md` and `docs/longform-tech.md`.
