# Architecture and integrations

TubeForge is a self-hosted content workspace. The loopback dashboard creates durable jobs; workers claim and execute stages, retain checkpoints and present scripts, previews and final artifacts for explicit review. Publishing has its own destination and approval gates. See [API workflow](operations/api-workflow.md), [batch plans](batch-plans.md), [Clips](clips.md) and [render spine](render-spine.md). Long-form narration is supported; normal long-form video rendering remains a separate limitation.

## AI and local rendering

The selected Codex or Claude host runner receives a structured request and returns validated JSON narration and scene directions. The application owns timing, speech, composition, encoding and review; the CLI does not directly render a production Short. The runners use authenticated host CLI sessions over local sockets, separating CLI login from containers and avoiding a direct model API key in the application. This can fit an existing operator subscription, but usage limits, billing and terms depend on the provider; it is not inherently free or private. Live calls require operator authorization. See [script routing](script-routing.md), [Codex runtime](deploy/codex-runner-runtime.md), and the tracked [Claude service](deploy/tubeforge-claude-runner.service) and [launcher](../scripts/run_claude_runner.sh). The Codex container under `deploy/codex-runner/` is a separate deployment option; Claude runs as a host user service. Adjust the service paths for your host.

Shared media stages synthesize voice with local Kokoro or Piper, derive word timing, mix, master and finish with FFmpeg. Some features need additional local models and can be slow or memory intensive on modest hardware. The Kahani path uses HyperFrames and a small Remotion API shim for its React templates; this is not a general Remotion rendering integration. `scripts/docu_make.py` also supports operator-supplied images or opt-in Codex CLI image requests, subject to availability and usage limits. No Claude image generation or automated Gemini CLI integration is claimed.

## Platforms and credentials

YouTube connection and delivery use Google OAuth and YouTube Data API v3. The delivery path has fake-service coverage; live upload verification is pending. Instagram Login connection exists; publishing is disabled pending integration and approval. Platform setup and limitations are in [platform integrations](operations/platform-integrations.md). Passwords, account token encryption and secret handling are described in [SECURITY.md](../SECURITY.md).

## Agent context

Project content skills are canonical in `.agents/skills/`; shared coding skills and client setup are indexed in [agent-kit](../agent-kit/README.md). Load only the skills relevant to the task and follow the [content contract](content-skills-contract.md) for content work. The tracked [code map](code-graph/CODE_MAP.md) and compressed `graph.json.gz` help agents locate code on a fresh clone; the graph is structural, may be stale and does not replace source inspection.
