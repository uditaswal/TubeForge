"""Clip allowance and estimates for the Clips page (read-only)."""
from fastapi import HTTPException, Request

from tubeforge.core import runtime_settings
from tubeforge.pipeline.clip_budget import allowance


def register_clip_budget_routes(app, runtime):
    @app.get("/api/clip-budget", tags=["clips"])
    def budget(request: Request):
        if runtime.auth.session(request.cookies.get("tubeforge_session")) is None:
            raise HTTPException(status_code=403, detail="Sign in to see the allowance")
        values = runtime_settings.shared()
        return {"allowance": allowance(app.state.settings.pipeline.claude.socket_path),
                "clip_limit_setting": {"value": values.value("clips.claude_calls_per_day", 12), "meaning": "the daily clip limit you chose in Settings; it is a ceiling, not what remains"}}
