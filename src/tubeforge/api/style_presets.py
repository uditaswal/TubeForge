"""Read-only style preset listing for the Studio application."""
from tubeforge.domain.style_presets import DEFAULT_ID, load_style_presets
from tubeforge.media.audio_presets import load_presets


def register_style_preset_routes(app, runtime):
    # Mirrors GET /api/story-profiles and /api/script-routing: configuration listings carry no explicit session check.
    @app.get('/api/style-presets', tags=['videos'])
    def list_style_presets():
        audio = load_presets()
        presets = []
        for preset in load_style_presets().values():
            found = audio[preset.audio_preset]
            presets.append({**preset.model_dump(), 'audio': {'label': found.label, 'description': found.description}})
        return {
            'default': DEFAULT_ID,
            'presets': presets,
            'audio_presets': [{'id': a.id, 'label': a.label, 'description': a.description} for a in audio.values()],
        }
