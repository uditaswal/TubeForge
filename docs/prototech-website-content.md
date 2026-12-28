# ProtoTech Website Content Integration (`prototech.co.in`)

This feature extends TubeForge's long-form educational tech pipeline with a reusable website content stage that turns one video's verified artifacts into an interconnected YouTube video, GitHub project, companion Markdown article, embedded interactive labs, quiz definition, and Learn course manifest entry.

Existing GitHub project repositories (`pulsepay-sysdesign`, `cartpulse-dsa`), runnable labs, quizzes, video rendering stages, and YouTube publishing/scheduling remain completely intact.

## Architecture (`src/tubeforge/website/`)

| Module | Responsibility |
| --- | --- |
| `contract.py` | Loads authoritative `prototech-content` docs (`AGENTS.md`, `CONTENT_PUBLISHING_GUIDE.md`), all four Draft 2020-12 JSON schemas (`article`, `course`, `lab`, `quiz`), and the supported lab component list (`schemas/lab.schema.json` `component.enum` or component registry). Missing, empty, or invalid files keep remote publishing blocked under the provisional contract. |
| `models.py` | Typed source bundle, `prototech-content`-compliant lab/quiz manifests, local pending component requests, and content bundle contracts. |
| `article.py` | Builds `schemas/article.schema.json` frontmatter + independent Markdown with `::lab{id="..."}` / `::quiz{id="..."}` directives (zero raw HTML/HTML comments/MDX). Preserves operator overrides and manual sections via the local `editorial-overrides.json` sidecar without duplication. |
| `labs.py` | Evaluates lab suitability by domain, emits `schemas/lab.schema.json` manifests (`component`+`config` when verified and supported, or `externalUrl` ONLY when an external runnable lab is explicitly verified), and writes structured local `ComponentRequest` files under `component-requests/` so forthcoming README-only folders never render a misleading "Open lab" button. |
| `quizzes.py` | Converts existing `quizzes.json` into `schemas/quiz.schema.json` manifests without altering GitHub exercises or fabricating absent `quiz.py` links. |
| `courses.py` | Maintains `schemas/course.schema.json` manifests (`system-design`, `dsa`, `ai-engineering`) with file-locked, atomic, conflict-checked merging (`merge_and_write_course_file`). |
| `validator.py` | Runs full Draft 2020-12 schema validation, zero-HTML/MDX/active-JSON security checks, directive/course bidirectional checks, and read-only on-disk SHA-256 + contract-fingerprint integrity validation (`validate_bundle_dir`). |
| `exporter.py` | Reuses `longform_tech.parse_script`, stores portable checkout-relative source paths, writes local bundles under `data/website-content/<slug>/`, preserves attached YouTube metadata, and lists backfill candidates. |
| `publisher.py` | Branch-checked, preflighted Git publisher (`blog/<slug>/index.md`, `labs/`, `quizzes/`, `courses/`). Requires `target_branch` checked out first; rejects dirty planned files, stale/provisional reports, TOCTOU changes, pre-staged unrelated index files, path traversal, symlink escapes, and forbidden folders (`.github/`, `tools/`, `schemas/`). Keeps locks outside content folders (`$TMPDIR`), rolls back files/index on failure, and restricts opt-in pushes to verified `https://` remotes via a host-checked ephemeral `GIT_ASKPASS` helper with a minimal sanitized environment. Never calls Cloudflare or edits CI workflows. |

## Publishing lifecycle

1. Complete research, script, proofs, video render, study notes, and companion GitHub resources as usual.
2. Author or generate the companion article (`config/longform-tech/<slug>/article.md`) using `.agents/skills/prototech-article/SKILL.md`.
3. Export and validate locally (`make.py --stages website` or `scripts/website_content_cli.py generate`).
4. Attach `website_article`, `website_bundle`, and updated `description` (containing article + GitHub links) to the Generations job with `scripts/attach_generation_files.py`.
5. Link the companion article from the companion GitHub repo (`README.md` / episode folder).
6. **Fresh verified export before release (never bypass the contract fingerprint check):** If a bundle was initially drafted under the provisional contract (or its directory retains stale undeclared files), re-export it into a fresh isolated output directory against the verified `prototech-content` checkout (preserving `editorial-overrides.json`, manual sections, and attached YouTube metadata), or stage only the validated declared file set with `website_content_cli.py --repo-path <prototech-content> stage-release <slug> --out <fresh-empty-dir>`. Never copy a raw draft folder by hand and never bypass `integrity.stale_contract`.
7. After successful YouTube upload, attach the real video ID (`website_content_cli.py --repo-path <prototech-content> attach-youtube <slug> --video-id <ID>`), re-validate, dry-run, and publish one logical commit to `prototech-content`.
8. **Manual website publishing (`prototech-content/CONTENT_PUBLISHING_GUIDE.md`):** Commits and pushes to `prototech-content` do **not** deploy the website automatically, and the daily scheduled build is switched off for now. After pushing validated content to `prototech-content` `main`, the operator manually triggers the `Publish site` workflow in `prototech-web` (GitHub Actions -> **Publish site** -> **Run workflow**, or `gh workflow run publish.yml -R uditaswal/prototech-web`) and verifies the live page. TubeForge itself never invokes that workflow or Cloudflare deployment hooks.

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
  "course_id": "system-design",
  "episode_number": 3,
  "article_url": "https://prototech.co.in/blog/sd-ep03-latency/",
  "github_url": "https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-03"
}
```

`longform_tech.description()` automatically appends a **Resources** block containing those links without affecting specs that omit `website`.
