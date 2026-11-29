"""Shared media stages for every narrated TubeForge pipeline (Story Shorts, Kahani Shorts, Docu long form).

A new video style adds a *renderer*; it does not copy these stages. See ``docs/render-spine.md`` and
``tubeforge.pipeline.registry``.

- ``voice``: one local Kokoro engine per model, sentence-level synthesis with language from the voice id.
- ``word_timing``: multilingual line-anchored Whisper alignment with an estimate fallback.
- ``mastering``: voice polish, music carve, ducking and the two-pass loudness master.
- ``mix``: the narration-over-bed chain built from ``mastering`` (one place for the peak and compression rules).
- ``finish``: mux, the encoded Shorts loudness gate and the thumbnail frame.

Keep this package light to import: heavy dependencies (``kokoro_onnx``, ``faster_whisper``) load inside functions.
The clips engine (``tubeforge.clips``) stays self-contained by contract and does not import this package.
"""
