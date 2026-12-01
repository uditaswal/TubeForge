# One skill collection for coding agents

This repository is the versioned source. Claude, Codex and future coding clients share one installed snapshot. `catalog.json` is the discovery index; `manifests/` records every included resource hash. TubeForge's 18 production/content skills stay canonical in `.agents/skills/`, indexed without duplication. There are 123 skill entrypoints plus Genjutsu's shared `_jutsu` resources.

## Install and adapt

```sh
python agent-kit/tools/install.py --check
python agent-kit/tools/install.py --agent codex --agent claude --project-claude
```

The installer verifies source hashes, creates one snapshot under `~/.local/share/tubeforge-agent-kit/bundles/`, and links user skill roots to it. Existing user directories and unrelated symlinks are preserved; only links managed by this installer are upgraded. Older snapshots remain recoverable. Claude's existing user-root symlink to Codex is supported and deduplicated. `--project-claude` adds local discovery links to this checkout's canonical `.agents/skills`; no production prompt, installed wheel or pipeline is changed.

Start a new turn/session; restart the client if discovery is cached. Provider-managed system skills and app connectors remain provider-owned. Source portability does not make another client's MCP/browser/document tools available automatically.

For another client, identify its supported skill directory, then link the same snapshot:

```sh
python agent-kit/tools/install.py --target-root /absolute/path/to/that/agents/skills
```

Ask it: “Read TubeForge's agent-kit README and catalogue; adapt discovery and tool-name bindings for this client, reusing the same sources.” This supports future Antigravity/Gemini or Grok-backed clients without maintaining another authored skill collection. Grok is a model: the actual coding client determines its directory/config format, so no imaginary Grok plugin path is supplied.

## Choose a capability

| Need | Use | Boundary |
| --- | --- | --- |
| Illustration planning / editable character parts | `illustration-plan`, `vector-illustration` | Direct SVG authoring and real rendered review; no image model required |
| Reference-to-vector reconstruction | `image-to-svg` | Inspect the supplied reference; preserve semantic parts and report fidelity limits |
| Brushwork / organic backgrounds | `p5-brush`, `algorithmic-art` | Match the actual library version; host software-GL restrictions still apply |
| Visual direction / routing | `maestro` | Load a relevant module, not its entire library |
| Motion / design systems / site orchestration | Genjutsu `cast`, `paint`, `bunshin` | `_jutsu` is retained; map Claude-specific orchestration to the actual harness |
| GSAP APIs | Eight official `gsap-*` skills | Use the existing project engine |
| Three.js knowledge | Thirteen `threejs-*` skills | Host 3D/software-GL restrictions still apply |
| Reference style extraction | `design-dna` | Optional measurement scripts need Node/Sharp |
| Local sound effects | `earshot`, `real-sound`, Earshot MCP | Core/MCP installed; listening models are not installed and offline mode prevents hidden downloads |
| Recorded SFX | Clipwing `real-sfx` | Bundled uisfx cues retained; configure a real-recording library explicitly |
| Editable After Effects export | `hyperframes-to-after-effects` | Needs Adobe After Effects on Windows/macOS, not a working Debian adapter |
| Media discovery | `openverse-media`, Openverse MCP | Retain source, creator, licence and attribution; search is not reuse/publication approval |
| Narration / storyboard / quality / delivery | Canonical `yt-script`, `om-*`, `yt-*` | Existing content contract, production spine and exact reviews govern |
| Other existing coding/design/document work | Snapshotted user skills | Original installs preserved; client-specific tools remain prerequisites |

GSAP and Three.js core repositories are libraries, not skill packages. Their optional, exact Node packages are locked in `runtime/` and installed outside production under `~/.local/share/tubeforge-agent-kit/node-runtime`. No 3D scene is started. Openverse is an application monorepo; this integration searches its public API without deploying its database/web stack.

## MCP tools

Install the pinned Earshot package from GitHub; the same name on PyPI belongs to another project:

```sh
scripts/with_disk_tmp.sh uv tool install --python python3.11 'earshot[mcp] @ git+https://github.com/Leonxlnx/earshot@7a7f7c5c70d4a763a1eca4b3666af7c77e313f97'
python agent-kit/tools/configure_mcp.py          # review declarations
python agent-kit/tools/configure_mcp.py --apply  # register without replacing conflicts
```

Common declarations are in `mcp-servers.json`. The adapter registers user-scope stdio servers in both clients, with one Earshot CPU thread, a writable Numba cache and offline model behavior. Openverse uses its standard-library search function through the same isolated MCP 2.x environment. No credential is needed or copied into Git. A conflicting server is preserved and reported. The agent client owns server lifetimes; installation starts no daemon/watchers.

Read-only CLI examples:

```sh
python agent-kit/tools/openverse.py search images 'Himalayan mountain' --limit 3
python agent-kit/tools/openverse.py search audio 'forest ambience' --limit 3
```

## Sources and limits

Licence status of every bundled skill is generated into `../THIRD_PARTY_NOTICES.md` by `python agent-kit/tools/licences.py` (`--check` fails on restricted terms or stale notices). Skills whose rights are not established are kept out of git in `local-skills/` (list: `local-skills.md`; moving machines: `../docs/moving-machines.md`). Never add a skill whose licence forbids copying or distribution. `upstream-sources.json` pins the requested skill repositories and researched illustration additions; `licenses/` and package notices retain terms. Clipwing's README states scripts are MIT and bundled uisfx sounds are CC0. `metadata-adaptations.json` records header-only compatibility changes: concise descriptions, valid YAML and optional fields moved under metadata. Bodies and required sibling modules are preserved.

Existing user instructions, code and references are also archived. `excluded-local-resources.json` records omitted generated preview media/caches and six oversized legacy font files. Those fonts remain runtime dependencies for the optional old art engine; existing local installs retain them unchanged. Exact names/sizes/hashes are recorded rather than claiming they are bundled. Skills and heavyweight runtime packages/assets remain distinct; satisfy an optional engine's font/tool requirements before using it.

After a reviewed source update:

```sh
python agent-kit/tools/catalog.py
python agent-kit/tools/install.py --check
scripts/with_disk_tmp.sh python -m unittest discover -s agent-kit/tests -v
```

Push a reviewed feature branch. **Every merge into dev requires fresh explicit operator approval.** Publishing this collection to GitHub does not authorize a dev/main merge, paid calls, live uploads, provider changes or service restarts. In TubeForge, `yt-script` remains the sole production narrator; third-party references never replace application media/publishing services.

## Code-drawn illustration workflow

Research and candidate comparisons: `docs/code-art-skills-research.md`. For Shri Hanuman ji artwork, plan a dignified expression and recognizable silhouette, construct carefully shaped editable parts, inspect a rendered still at phone size and enlarged face/hand crops, and fix proportions before adding texture. Existing GSAP skills cover future articulated motion; installation alone does not verify visual quality. Keep `yt-script` as the production narration owner.

The vector helpers use CPU CairoSVG rather than WebGL. In this feature worktree a lightweight `.venv-code-art` has CairoSVG and Pillow; exact resolved versions are in `runtime/svg-preview-requirements.txt`. Recreate only when needed using `scripts/with_disk_tmp.sh uv venv --no-project --python python3.11 .venv-code-art`, then `scripts/with_disk_tmp.sh uv pip install --python .venv-code-art/bin/python -r agent-kit/runtime/svg-preview-requirements.txt`. Execute helper scripts with that interpreter. This is a local preview environment, not a new production renderer. The p5-brush skill's p5.js/v2 examples must be reconciled with any standalone v3.3.2 code before use.

Reusable devotional reel asset example: `examples/reel-art-hanuman-ji/ASSET_CARD.md`. Its short recipe reuses pinned geometry; see the example README for deterministic checks and limits.
