"""Shared normal Studio request expansion for manual and automatic batch intake."""
import hashlib
import json


def rotated_music_track(short, settings):
    """Choose a tagged track only when the brief explicitly asks for a matching mood.

    Selection happens before the request is persisted, so retries retain the same track.
    A topic or character alone is not evidence that a dramatic score fits.
    """
    from pathlib import Path
    from tubeforge.music_library import catalog
    from tubeforge.pipeline.music import MusicCatalog
    root = Path(settings.pipeline.voice.artifact_root).parent / 'music'
    library = root / 'library.json'
    if not library.is_file():
        return None
    query = catalog.infer_query(short.title + ' ' + short.concept)
    if not query.get('moods'):
        return None
    ranked = catalog.suggest(catalog.load(library), **query, seconds=short.length_s)
    if not ranked:
        return None
    chosen = ranked[0]
    # Use the existing publishing catalogue's registered identity; never import or mix media here.
    path = (root / chosen['file']).resolve()
    return next((track.name for track in MusicCatalog(root, settings.pipeline.video_generation.music_catalog).list()
                 if Path(track.path).resolve() == path), None)


def thumbnail_guidance(short):
    """The plan's `thumbnail: {text, visual}` as one sentence for the writer; None when the plan gave nothing."""
    thumb = getattr(short, 'thumbnail', None)
    parts = []
    if thumb is not None and (thumb.text or '').strip():
        parts.append('words on it: ' + thumb.text.strip())
    if thumb is not None and (thumb.visual or '').strip():
        parts.append('picture: ' + thumb.visual.strip())
    return '; '.join(parts)[:1000] or None


def build_batch_request(short, settings):
    from tubeforge.pipeline import registry   # one list decides which pipeline a batch/series profile uses

    if registry.for_batch_profile(getattr(short, "profile", None)).key == "kahani":
        return build_kahani_request(short, settings)
    return _build_base_request(short, settings)


def build_kahani_request(short, settings):
    """Build a Hindi Kahani request with the operator’s selected voice and script."""
    from tubeforge.domain.contracts import ContentRequest
    from tubeforge.providers.content.youtube_skills import KAHANI_PROFILE
    if short.profile != 'kahani':
        raise ValueError('Kahani request requires the Kahani profile')
    if not 30 <= short.length_s <= 60:
        raise ValueError('Kahani duration must be between 30 and 60 seconds')
    # Standard Shorts may fit an exact script by removing sentences. Kahani's
    # exact mode keeps the operator's whole narration; let the writer/plan
    # validator reject an incompatible length instead of silently shortening it.
    base = _build_base_request(short, settings, preserve_exact=True)
    from tubeforge.core import runtime_settings
    has_script = bool((short.narration or '').strip())
    exact = has_script and (short.script_mode == 'exact' if short.script_mode is not None
                            else runtime_settings.shared().value('script.exact_by_default', False))
    return ContentRequest.model_validate({**base.model_dump(mode='json'), 'prompt_version': KAHANI_PROFILE,
                                          'language': 'hi', 'voice_id': short.voice_id or 'hf_beta',
                                          'exact_script': bool(exact), 'script_fit_notes': (),
                                          'target_duration_seconds': short.length_s, 'music_track': None})


def _build_base_request(short, settings, *, preserve_exact=False):
    from tubeforge.api.app import VideoBriefRequest, _video_request, _reject_retired_format
    presets = settings.pipeline.video_generation.presets
    preset = next((name for name, value in presets.items() if value.aspect_ratio == '9:16' and value.minimum_duration_seconds <= short.length_s <= value.maximum_duration_seconds), None)
    if preset is None:
        raise ValueError("no configured vertical preset supports this short's length")
    payload = short.model_dump(mode='json')
    if payload.get('profile') is None:
        payload.pop('profile', None)
    if payload.get('voice_id') is None:
        payload.pop('voice_id', None)
    brief = dict(title=short.title,
        notes=('Unverified operator batch brief: ' + json.dumps(short.model_dump(mode='json', include={'title','concept','beats','hook','cta','claims_to_verify','sources','thumbnail','tags'}, exclude_defaults=True, exclude_none=True), ensure_ascii=False),),
        angle=short.concept, duration_seconds=short.length_s, preset=preset,
        voice_id=short.voice_id, script_model=short.script_model,
        captions_enabled=short.captions_enabled, language=short.language,
        review_mode='manual', ending=short.ending, channel_identity=short.channel,
        operator_script=(short.narration or '').strip() or None,
        exact_script=False if preserve_exact else {'exact': True, 'assist': False}.get(short.script_mode),
        music_track=short.music_track if short.music_track is not None else rotated_music_track(short, settings),
        thumbnail_guidance=short.thumbnail_guidance or thumbnail_guidance(short),
        audience=short.audience, visual_style=short.visual_style, visual_source=short.visual_source,
        show_source_credit=short.show_source_credit, show_mascot=short.show_mascot,
        channel_watermark=short.channel_watermark)
    if short.ai_guidance.strip():
        brief['notes'] += ('Operator script/visual editing guidance: ' + short.ai_guidance.strip(),)
    from pathlib import Path
    from tubeforge.pipeline.music import MusicCatalog
    available_music = (MusicCatalog(Path(settings.pipeline.voice.artifact_root).parent / "music", settings.pipeline.video_generation.music_catalog).names()
                       if brief["music_track"] else None)
    request = None
    if short.sources:
        # The plan's own sources become the evidence (page text is read at request time), so no web research runs.
        from fastapi import HTTPException
        from tubeforge.domain.contracts import SourceReference
        try:
            from urllib.parse import urlparse
            sources = tuple(SourceReference(source_id=f'plan-source-{index}', url=str(url), title=urlparse(str(url)).hostname or 'source')
                            for index, url in enumerate(short.sources, 1))
            request = _video_request(VideoBriefRequest(**brief, sources=sources), settings, available_music=available_music)
        except (HTTPException, ValueError):
            request = None  # an unreadable page must not block the day: fall back to the research path below
    if request is None:
        request = _video_request(VideoBriefRequest(**brief), settings, available_music=available_music)
        request = request.model_copy(update={'sources': tuple(
            source.model_copy(update={'title': 'Unverified operator batch brief'}) if source.source_id == 'operator-notes' else source
            for source in request.sources)})
    _reject_retired_format(request, settings)
    return request
