# ProtoTech Website Content Integration (`prototech.co.in`)

This feature extends TubeForge's long-form educational tech pipeline with a reusable website content stage that turns one video's verified artifacts into an interconnected YouTube video, GitHub project, companion Markdown article, embedded interactive labs, quiz definition, and Learn course manifest entry.

Existing GitHub project repositories (`pulsepay-sysdesign`, `cartpulse-dsa`), runnable labs, quizzes, video rendering stages, and YouTube publishing/scheduling remain completely intact.

## Architecture (`src/tubeforge/website/`)

| Module | Responsibility |
| --- | --- |
| `contract.py` | Loads authoritative `prototech-content` docs (`AGENTS.md`, `CONTENT_PUBLISHING_GUIDE.md`), JSON schemas, and the supported interactive lab component registry. Falls back to a clearly marked provisional contract and hard-blocks remote publishing until verified. |
| `models.py` | Typed source bundle, lab config, pending component request, quiz, and content bundle contracts. |
| `article.py` | Builds structured YAML frontmatter + independent educational Markdown (never raw transcripts, never JS/HTML/MDX). Preserves manual `editorial_overrides` and `<!-- prototech:manual-start --> ... <!-- prototech:manual-end -->` blocks across re-exports. |
| `labs.py` | Evaluates lab suitability by domain (System Design, DSA, AI, Networking, Databases), generates JSON configs referencing `component_id` and existing GitHub labs, and creates structured `ComponentRequest` files when a required component is not yet supported. |
| `quizzes.py` | Converts existing `quizzes.json` into validated website quiz JSON while referencing larger coding/PR-audit exercises in GitHub without modifying them. |
| `courses.py` | Maintains Learn course manifests (`system-design-ai-era`, `dsa-ai-era`, `ai-engineering`) with conflict-safe concurrent merging (`merge_course_manifest`), reusing existing courses and never duplicating full articles or notes. |
| `validator.py` | Runs 13 quality-control checks (schema, sources, code fences, placeholders, secret patterns, no-JS/HTML/MDX, YouTube honesty, GitHub links, Markdown depth, lab fallback/requests, quiz answers/explanations, course refs, duplicate IDs). Failures stay in `review_queue`. |
| `exporter.py` | Discovers episode artifacts, writes local bundles under `data/website-content/<slug>/`, attaches real YouTube IDs post-upload, previews pending bundles, and lists historical backfill candidates. |
| `publisher.py` | Least-privilege Git commit adapter (`dry-run`, `publish`, `retry`). Hard-blocks if `website.publishing_enabled` is off, contract is unverified, validation failed, approval is missing, or YouTube video ID is missing for non-draft publish. Never calls Cloudflare or modifies `.github/workflows/`. |

## Publishing lifecycle

1. Complete research, script, proofs, video render, study notes, and companion GitHub resources as usual.
2. Author or generate the companion article (`config/longform-tech/<slug>/article.md`) using `.agents/skills/prototech-article/SKILL.md`.
3. Export and validate locally (`make.py --stages website` or `scripts/website_content_cli.py generate`).
4. Attach `website_article`, `website_bundle`, and updated `description` (containing article + GitHub links) to the Generations job with `scripts/attach_generation_files.py`.
5. Link the companion article from the companion GitHub repo (`README.md` / episode folder).
6. After successful YouTube upload, attach the real video ID (`website_content_cli.py attach-youtube <slug> --video-id <ID>`), re-validate, dry-run, and publish one logical commit to `prototech-content`.
7. The static website publishes automatically on its daily scheduled build — TubeForge never triggers Cloudflare builds or deployment hooks.

## CLI commands (`scripts/website_content_cli.py`)

```bash
PY="PYTHONPATH=src:. .venv-benchmark/bin/python"

# Check prototech-content contract status
$PY scripts/website_content_cli.py contract

# Generate & validate locally for an episode (zero paid calls, no video re-render)
$PY scripts/website_content_cli.py generate --config config/longform-tech/sd-ep03 --work data/longform-tech/sd-ep03-v2

# Preview, validate, and dry-run publishing
$PY scripts/website_content_cli.py preview sd-ep03-latency
$PY scripts/website_content_cli.py validate sd-ep03-latency
$PY scripts/website_content_cli.py dry-run sd-ep03-latency

# Attach real YouTube ID once uploaded, then publish (only when enabled + verified + approved)
$PY scripts/website_content_cli.py attach-youtube sd-ep03-latency --video-id <11-char-id>
$PY scripts/website_content_cli.py publish sd-ep03-latency --approved-by operator
$PY scripts/website_content_cli.py retry sd-ep03-latency --approved-by operator

# List historical backfill candidates (read-only; pass --slugs to export explicitly, never auto-publishes)
$PY scripts/website_content_cli.py backfill
```

## Configuration & credentials

Configure behavior on `/settings` under **ProtoTech website** (`docs/settings.md`):
- `website.publishing_enabled` (default `false`)
- `website.repo_path` (local path to `prototech-content`)
- `website.target_branch` (default `main`)
- `website.export_dir` (default `data/website-content`)
- `website.publish_mode` (`draft` or `auto`, default `draft`)
- `website.require_approval` (default `true`)
- `website.max_retries` (default `3`)
- `website.base_url` (default `https://prototech.co.in`)

Remote Git pushes use a dedicated least-privilege token in `.env` (`TUBEFORGE_PROTOTECH_CONTENT_TOKEN`, scoped only to `prototech-content`; see `.env.example`). Tokens are never printed in prompts, logs, commit history, or generated content.

## Linking article & GitHub URLs in YouTube descriptions

Add a `website` block to `config/longform-tech/<slug>/spec.json`:

```json
"website": {
  "course_id": "system-design-ai-era",
  "episode_number": 3,
  "article_url": "https://prototech.co.in/articles/sd-ep03-latency",
  "github_url": "https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-03"
}
```

`longform_tech.description()` automatically appends a **Resources** block containing those links without affecting specs that omit `website`.
