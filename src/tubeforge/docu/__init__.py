"""Illustrated documentary pipeline: a topic-agnostic, landscape, 10-minute narrated film from stills.

script plan -> image checklist -> images (Codex CLI, a folder the operator fills, or labelled placeholders) -> Kokoro
narration -> word timing -> Ken Burns shots -> captions -> mastered audio -> one MP4. See ``docs/docu-video-plan.md``.
Every model, voice and image call is injected, so the package imports light and tests run without tokens.
"""
