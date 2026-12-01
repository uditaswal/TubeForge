"""Authenticated profile controls on the existing Studio application."""
from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from tubeforge.db.story_profiles import StoryProfile, StoryProfileRepository


class SaveProfile(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expected_revision: int = Field(ge=0)
    settings: StoryProfile


def register_story_profile_routes(app, runtime):
    repo = StoryProfileRepository(runtime.database.session_factory)

    @app.get('/api/story-profiles')
    def list_profiles():
        return repo.list()

    @app.put('/api/story-profiles/{profile_id}')
    def save_profile(profile_id: str, value: SaveProfile, request: Request):
        import re
        if not re.fullmatch(r'[a-z0-9-]{1,80}', profile_id):
            raise HTTPException(422, detail='use a lowercase profile ID with hyphens')
        login = runtime.auth.session(request.cookies.get('tubeforge_session'))
        if login is None:
            raise HTTPException(401, detail='Studio sign-in is required')
        try:
            return repo.save(profile_id, value.settings, expected_revision=value.expected_revision, actor=login.user_id)
        except ValueError as error:
            raise HTTPException(409, detail=str(error)) from error
