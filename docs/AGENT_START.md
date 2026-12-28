# New to this repository? Start your AI agent here

TubeForge makes videos on your own machine. You can drive it two ways, together or alone:

- **Browser:** the Studio dashboard at `https://127.0.0.1:62065` ([setup](SETUP.md)).
- **An AI agent** (Claude Code, Codex or similar) in this folder, also [from your phone](phone-agent-setup.md).

## Paste this as your first message

```text
You are working in the TubeForge repository for the first time. Do not change anything yet.

1. Read AGENTS.md (rules), then docs/HANDOFF.md (current state), then docs/AGENT_START.md.
2. Use the `codegraph` MCP tools (`codegraph_explore`, `codegraph_impact`, `codegraph_search`) or CLI
   (`~/.local/bin/codegraph`) before grepping/reading source files. Do not search data/, models/, artifacts/ or media files.
3. Never read .env files or credentials. Never publish, upload, push, merge, spend money or change the
   publishing release rule unless I ask for that exact action.
4. Then tell me in under 15 lines: what this project does, what is half-finished, which checks you
   would run, and anything you need from me. Ask nothing you can find in the repository.
```

## Then ask for work

- **A video:** "Make a Short about …" or "Make a long video about …". The agent first shows the intake
  questions and the paid steps ([video-intake.md](video-intake.md)); reply `go`.
- **A change:** say what you want to see when it is done. The agent follows [AGENTS.md](../AGENTS.md).

## Where things are

| You want | Read or run |
|---|---|
| Which file does what | `codegraph` ([codegraph.json](../codegraph.json)), [ARCHITECTURE.md](ARCHITECTURE.md) |
| Make a video from the command line | [VIDEO_CREATION_GUIDE.md](VIDEO_CREATION_GUIDE.md) |
| Long explainer videos | [longform-tech.md](longform-tech.md) |
| ProtoTech website companion articles | [prototech-website-content.md](prototech-website-content.md), `.agents/skills/prototech-article/SKILL.md` |
| Tech Shorts | [tech-short.md](tech-short.md) |
| Series episodes | [series-production.md](series-production.md) |
| Voice rules | [speech-pipeline.md](speech-pipeline.md) |
| What a video must look like | [SHORT_FORM_VIDEO_RULEBOOK.md](SHORT_FORM_VIDEO_RULEBOOK.md), [motion-craft.md](motion-craft.md) |
| Uploading and the release rule | [vidiq-publishing.md](vidiq-publishing.md) |
| All other documents | [README.md](README.md) |

## Things that catch new agents

- Run Python as `.venv-benchmark/bin/python` with `PYTHONPATH=src`.
- One heavy job at a time (render, full test run). While tests run, run nothing else.
- Restart `web` and `worker` after code changes: `docker compose restart web worker`.
- Finished files appear in **Generations**; add an outside file with `scripts/import_videos.py`.
- Tests passing does not mean a video is good: look at its frames.
