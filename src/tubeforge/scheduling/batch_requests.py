"""Shared normal Studio request expansion for manual and automatic batch intake."""
import hashlib
import json


def rotated_music_track(short, settings):
    """Choose a tagged track only when the brief explicitly asks for a matching mood.

    Selection happens before the request is persisted, so retries retain the same track.
    A topic or character alone is not evidence that a dramatic score fits.
    """
    import re
    from pathlib import Path
    from tubeforge.pipeline.music import MusicCatalog

    text = ' '.join(str(getattr(short, field, '') or '') for field in ('title', 'concept')).casefold()
    if re.search(r'\b(explain|explanation|explained|overview|educational|simple|analysis|history)\b', text):
        return None
    phrases = {
        'war': ('battle music', 'war music', 'battle scene', 'war scene', 'battle sequence', 'war sequence'),
        'grief': ('grief', 'grieving', 'sorrow', 'tragic', 'sad', 'mourning'),
        'romance': ('romance', 'romantic', 'love story'),
        'joy': ('joyful', 'celebration', 'celebratory', 'happy'),
        'devotional': ('devotional', 'prayer', 'meditation'),
    }
    matches = [theme for theme, words in phrases.items() if any(re.search(r'(?<!\w)' + re.escape(word) + r'(?!\w)', text) for word in words)]
    if len(matches) != 1:
        return None
    root = Path(settings.pipeline.voice.artifact_root).parent / 'music'
    catalog = MusicCatalog(root, settings.pipeline.video_generation.music_catalog)
    eligible = sorted((track.name for track in catalog.list() if matches[0] in track.themes and (not track.collection or (track.collection == 'mahabharata' and re.search(r'\bmahabharat(?:a)?\b', text)))), key=str.casefold)
    if not eligible:
        return None
    day = short.publish_at.date().isoformat() if short.publish_at else 'unscheduled'
    digest = hashlib.sha256(f'{day}:{short.id}'.encode()).digest()
    return eligible[int.from_bytes(digest[:4], 'big') % len(eligible)]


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
    from tubeforge.api.app import VideoBriefRequest, _video_request, _reject_retired_format
    presets = settings.pipeline.video_generation.presets
    preset = next((name for name, value in presets.items() if value.aspect_ratio == '9:16' and value.minimum_duration_seconds <= short.length_s <= value.maximum_duration_seconds), None)
    if preset is None:
        raise ValueError("no configured vertical preset supports this short's length")
    brief = dict(title=short.title,
        notes=('Unverified operator batch brief: ' + json.dumps(short.model_dump(mode='json', include={'title','concept','beats','hook','cta','claims_to_verify','sources','thumbnail','tags'}, exclude_defaults=True, exclude_none=True), ensure_ascii=False),),
        angle=short.concept, duration_seconds=short.length_s, preset=preset,
        voice_id=short.voice_id, script_model=short.script_model,
        captions_enabled=short.captions_enabled, language=short.language,
        review_mode='manual', ending=short.ending, channel_identity=short.channel,
        operator_script=(short.narration or '').strip() or None,
        exact_script={'exact': True, 'assist': False}.get(short.script_mode),
        video_style='story',  # the approved look; Classic is the legacy renderer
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
