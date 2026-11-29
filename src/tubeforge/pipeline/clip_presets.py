"""Creator presets for Clips: saved starting choices, applied and frozen per job, plus reusable posting copy.

Self-contained on purpose. It never touches clip selection, rendering, revisions or review gates; it only decides *what
inputs a new clip job is created with* and *what title/description/tags are suggested when the finished clip is posted*.

Resolution order for each supported input: an explicit value sent with the run (``false``, ``0`` and ``""`` count) beats the
preset's saved value, which beats the system default. Editing, renaming or archiving a preset never changes a job: the
job's own frozen request is what runs, and ``clip_job_presets`` keeps the snapshot it was started from.
"""
from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any, Callable
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from tubeforge.core import runtime_settings
from tubeforge.db.clip_presets import ClipJobPresetRecord, ClipPostCopyRecord, ClipPresetRecord

SYSTEM_DEFAULTS: dict[str, Any] = {"clip_count": 3, "max_duration_seconds": 60, "captions_enabled": True, "guidance": None}
DEFAULT_FIELDS = tuple(SYSTEM_DEFAULTS)
EDITOR_DEFAULT_FIELDS = ("caption_template", "caption_language", "caption_source_language", "framing")
COPY_VARIABLES = ("clip_title", "clip_description", "clip_duration")
MAX_PRESETS_PER_OWNER = 50
TITLE_LIMIT, DESCRIPTION_LIMIT, TAG_LIMIT, TAG_LENGTH = 100, 5_000, 30, 40
_PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


class PresetError(Exception):
    """A refusal the operator should read. ``status`` is the HTTP status the API maps it to."""
    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def _now() -> datetime:
    return datetime.now(UTC)


def max_clip_seconds(default: int = 900) -> int:
    return int(runtime_settings.shared().value("clips.max_clip_seconds", default))


# ---- validation ----------------------------------------------------------------------------------------------------

def validate_defaults(values: dict[str, Any] | None, *, limit: int | None = None) -> dict[str, Any]:
    """Validate run inputs and editor choices; omitted choices stay omitted."""
    values = dict(values or {})
    unknown = sorted(set(values) - set(DEFAULT_FIELDS + EDITOR_DEFAULT_FIELDS))
    if unknown:
        raise PresetError("Not a supported preset choice: " + ", ".join(unknown))
    clean: dict[str, Any] = {}
    if values.get("clip_count") is not None:
        count = values["clip_count"]
        if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= 12:
            raise PresetError("Clip count must be a whole number from 1 to 12.")
        clean["clip_count"] = count
    if values.get("max_duration_seconds") is not None:
        seconds = values["max_duration_seconds"]
        if isinstance(seconds, bool) or not isinstance(seconds, int) or not 10 <= seconds <= 900:
            raise PresetError("Longest clip must be a whole number of seconds from 10 to 900.")
        allowed = limit if limit is not None else max_clip_seconds()
        if seconds > allowed:
            raise PresetError(f"Longest clip is {seconds} s but Settings caps clips at {allowed} s. Lower it or raise the Settings limit.")
        clean["max_duration_seconds"] = seconds
    if "captions_enabled" in values and values["captions_enabled"] is not None:
        if not isinstance(values["captions_enabled"], bool):
            raise PresetError("Captions must be on or off.")
        clean["captions_enabled"] = values["captions_enabled"]
    if "guidance" in values and values["guidance"] is not None:
        if not isinstance(values["guidance"], str) or len(values["guidance"]) > 1_000:
            raise PresetError("Guidance must be text of at most 1,000 characters.")
        clean["guidance"] = values["guidance"].strip() or None if values["guidance"] is not None else None
    editor = {key: values[key] for key in EDITOR_DEFAULT_FIELDS if values.get(key) is not None}
    if editor.get("framing") == "reaction":
        raise PresetError("Choose automatic, center or gameplay framing.")
    if editor:
        from pydantic import ValidationError
        from tubeforge.domain.clip_edits import ClipEdit
        packet = {"ranges": [{"start_us": 0, "end_us": 3_000_000}],
                  "captions": clean.get("captions_enabled", True), **editor}
        if editor.get("framing") == "gameplay":
            packet["framing_spec"] = {}
        try:
            ClipEdit.model_validate(packet)
        except ValidationError as error:
            raise PresetError("Invalid editor choices: " + "; ".join(item["msg"] for item in error.errors())) from error
        clean.update(editor)
    return clean


def _check_template(label: str, text: str, limit: int) -> str:
    if len(text) > limit:
        raise PresetError(f"{label} template is longer than {limit} characters.")
    remainder = _PLACEHOLDER.sub("", text)
    if "{" in remainder or "}" in remainder:
        raise PresetError(f"{label} template has a stray brace. Use only " + ", ".join("{" + name + "}" for name in COPY_VARIABLES) + ".")
    for name in _PLACEHOLDER.findall(text):
        if name not in COPY_VARIABLES:
            raise PresetError(f"{label} template uses {{{name}}}, which is not available. Use " + ", ".join("{" + n + "}" for n in COPY_VARIABLES) + ".")
    return text


def validate_copy(values: dict[str, Any] | None, *, templates: bool) -> dict[str, Any]:
    """Posting-copy fields. For presets they are templates; for a job's own override they are literal text."""
    values = dict(values or {})
    allowed = {"title", "description", "tags"}
    unknown = sorted(set(values) - allowed)
    if unknown:
        raise PresetError("Not a posting-copy field: " + ", ".join(unknown))
    clean: dict[str, Any] = {}
    for field, limit in (("title", TITLE_LIMIT), ("description", DESCRIPTION_LIMIT)):
        if values.get(field) is None:
            continue
        if not isinstance(values[field], str):
            raise PresetError(f"The {field} must be text.")
        text = values[field]
        if templates:
            _check_template(field.capitalize(), text, limit * (3 if field == "title" else 1))
        elif len(text.strip()) > limit:
            raise PresetError(f"The {field} is longer than {limit} characters.")
        clean[field] = text if templates else text.strip()
    if values.get("tags") is not None:
        tags = values["tags"]
        if not isinstance(tags, list) or len(tags) > TAG_LIMIT or any(not isinstance(tag, str) for tag in tags):
            raise PresetError(f"Tags must be a list of at most {TAG_LIMIT} short words.")
        cleaned = [re.sub(r"\s+", " ", tag).strip().lstrip("#") for tag in tags]
        cleaned = [tag for tag in dict.fromkeys(cleaned) if tag]
        if any(len(tag) > TAG_LENGTH for tag in cleaned):
            raise PresetError(f"A tag is longer than {TAG_LENGTH} characters.")
        clean["tags"] = cleaned
    return clean


def render_template(text: str, variables: dict[str, Any], limit: int) -> str:
    """Substitute the allowlisted variables only; nothing else is evaluated."""
    rendered = _PLACEHOLDER.sub(lambda match: str(variables.get(match.group(1), "")), text)
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"[ \t]{2,}", " ", rendered)).strip()[:limit]


# ---- identity of effective copy ---------------------------------------------------------------------------------------

def copy_identity(value: dict[str, Any]) -> str:
    import hashlib
    return hashlib.sha256(json.dumps({key: value.get(key) for key in ("title", "description", "tags")}, sort_keys=True).encode()).hexdigest()


def _public(row: ClipPresetRecord) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "version": row.version, "archived": row.archived, "defaults": json.loads(row.defaults_json),
            "copy": json.loads(row.copy_json), "created_at": row.created_at.isoformat(), "updated_at": row.updated_at.isoformat()}


class PresetService:
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self.sessions = session_factory

    # -- presets --------------------------------------------------------------------------------------------------
    def _owned(self, session: Session, owner: str, preset_id: str) -> ClipPresetRecord:
        row = session.get(ClipPresetRecord, preset_id)
        if row is None or row.owner_user_id != owner:
            raise PresetError("That preset does not exist.", 404)
        return row

    def _clean_name(self, name: Any) -> str:
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise PresetError("Give the preset a name of 1 to 60 characters.")
        return re.sub(r"\s+", " ", name).strip()

    def _unique(self, session: Session, owner: str, name: str, ignore: str | None = None) -> None:
        for row in session.scalars(select(ClipPresetRecord).where(ClipPresetRecord.owner_user_id == owner, ClipPresetRecord.archived.is_(False))):
            if row.id != ignore and row.name.casefold() == name.casefold():
                raise PresetError(f"You already have an active preset called “{row.name}”.", 409)

    def list(self, owner: str, *, include_archived: bool = False) -> list[dict[str, Any]]:
        with self.sessions() as session:
            query = select(ClipPresetRecord).where(ClipPresetRecord.owner_user_id == owner).order_by(ClipPresetRecord.name)
            return [_public(row) for row in session.scalars(query) if include_archived or not row.archived]

    def get(self, owner: str, preset_id: str) -> dict[str, Any]:
        with self.sessions() as session:
            return _public(self._owned(session, owner, preset_id))

    def create(self, owner: str, name: Any, defaults: dict[str, Any] | None, copy: dict[str, Any] | None) -> dict[str, Any]:
        name = self._clean_name(name)
        clean_defaults, clean_copy = validate_defaults(defaults), validate_copy(copy, templates=True)
        now = _now()
        with self.sessions.begin() as session:
            active = [row for row in session.scalars(select(ClipPresetRecord).where(ClipPresetRecord.owner_user_id == owner, ClipPresetRecord.archived.is_(False)))]
            if len(active) >= MAX_PRESETS_PER_OWNER:
                raise PresetError(f"You can keep {MAX_PRESETS_PER_OWNER} active presets. Archive one first.", 409)
            self._unique(session, owner, name)
            row = ClipPresetRecord(id=uuid4().hex, owner_user_id=owner, name=name, version=1, archived=False, defaults_json=json.dumps(clean_defaults, sort_keys=True),
                                   copy_json=json.dumps(clean_copy, sort_keys=True), created_at=now, updated_at=now)
            session.add(row)
            session.flush()
            return _public(row)

    def update(self, owner: str, preset_id: str, expected_version: Any, changes: dict[str, Any]) -> dict[str, Any]:
        if isinstance(expected_version, bool) or not isinstance(expected_version, int):
            raise PresetError("Send the version you edited from (expected_version).")
        unknown = sorted(set(changes) - {"name", "defaults", "copy"})
        if unknown:
            raise PresetError("Cannot change: " + ", ".join(unknown))
        with self.sessions.begin() as session:
            row = self._claim(session, owner, preset_id, expected_version, "Reload and re-apply your edit.", allow_archived=False)
            if "name" in changes:
                name = self._clean_name(changes["name"])
                self._unique(session, owner, name, ignore=row.id)
                row.name = name
            if "defaults" in changes:
                row.defaults_json = json.dumps(validate_defaults(changes["defaults"]), sort_keys=True)
            if "copy" in changes:
                row.copy_json = json.dumps(validate_copy(changes["copy"], templates=True), sort_keys=True)
            row.updated_at = _now()
            session.flush()
            return _public(row)

    def _claim(self, session: Session, owner: str, preset_id: str, expected_version: int, hint: str, *, allow_archived: bool) -> ClipPresetRecord:
        """Take the version bump first, as one conditional UPDATE, so two writers can never both succeed from the same version."""
        statement = update(ClipPresetRecord).where(ClipPresetRecord.id == preset_id, ClipPresetRecord.owner_user_id == owner, ClipPresetRecord.version == expected_version)
        if not allow_archived:
            statement = statement.where(ClipPresetRecord.archived.is_(False))
        if session.execute(statement.values(version=expected_version + 1)).rowcount != 1:
            row = self._owned(session, owner, preset_id)
            session.refresh(row)
            if row.archived and not allow_archived:
                raise PresetError("This preset is archived. Duplicate it to make an editable one.", 409)
            raise PresetError(f"This preset changed since you opened it (now version {row.version}). {hint}", 409)
        row = self._owned(session, owner, preset_id)
        session.refresh(row)
        return row

    def duplicate(self, owner: str, preset_id: str) -> dict[str, Any]:
        with self.sessions() as session:
            source = _public(self._owned(session, owner, preset_id))
        name = f"{source['name'][:52]} copy"
        existing = {item["name"].casefold() for item in self.list(owner)}
        index = 2
        while name.casefold() in existing:
            name, index = f"{source['name'][:48]} copy {index}", index + 1
        return self.create(owner, name, source["defaults"], source["copy"])

    def archive(self, owner: str, preset_id: str, expected_version: Any) -> dict[str, Any]:
        if isinstance(expected_version, bool) or not isinstance(expected_version, int):
            raise PresetError("Send the version you are archiving (expected_version).")
        with self.sessions.begin() as session:
            row = self._claim(session, owner, preset_id, expected_version, "Reload first.", allow_archived=True)
            row.archived, row.updated_at = True, _now()
            session.flush()
            return _public(row)

    # -- resolution -----------------------------------------------------------------------------------------------
    def resolve(self, owner: str, preset_id: str | None, preset_version: int | None, explicit: dict[str, Any], session: Session | None = None) -> dict[str, Any]:
        """The inputs a job starts with and where each came from. Raises instead of ignoring a bad value."""
        preset: dict[str, Any] | None = None
        if preset_id:
            def load(db: Session) -> dict[str, Any]:
                return _public(self._owned(db, owner, preset_id))
            if session is not None:
                preset = load(session)
            else:
                with self.sessions() as db:
                    preset = load(db)
            if preset["archived"]:
                raise PresetError("That preset is archived. Pick an active one or none.", 409)
            if preset_version is not None and preset_version != preset["version"]:
                raise PresetError(f"The preset changed to version {preset['version']} since this form loaded. Re-select it to see the new choices.", 409)
        resolved, provenance = dict(SYSTEM_DEFAULTS), {field: "default" for field in DEFAULT_FIELDS}
        for field, value in ((preset or {}).get("defaults") or {}).items():
            if field in DEFAULT_FIELDS:
                resolved[field], provenance[field] = value, "preset"
        for field, value in explicit.items():
            if field in DEFAULT_FIELDS:
                resolved[field], provenance[field] = value, "run"
        resolved = {**SYSTEM_DEFAULTS, **validate_defaults({key: value for key, value in resolved.items() if value is not None or key == "guidance"})}
        resolved.setdefault("guidance", None)
        editor = {key: value for key, value in ((preset or {}).get("defaults") or {}).items() if key in EDITOR_DEFAULT_FIELDS}
        if not resolved["captions_enabled"] and editor.get("caption_language", "original") != "original":
            editor["caption_language"] = "original"
            editor.pop("caption_source_language", None)
        return {"inputs": resolved, "provenance": provenance, "preset": preset, "editor_defaults": editor}

    def create_job(self, owner: str, jobs: Any, job_id: str, preset_id: str | None, preset_version: int | None, explicit: dict[str, Any],
                   build_request: Callable[[dict[str, Any]], Any]) -> tuple[Any, dict[str, Any]]:
        """Create the job and its snapshot in one transaction: both exist or neither does."""
        try:
            with self.sessions.begin() as session:
                resolution = self.resolve(owner, preset_id, preset_version, explicit, session)
                job = jobs.create(job_id, build_request(resolution["inputs"]), transaction=session)
                preset = resolution["preset"]
                snapshot = {"inputs": resolution["inputs"], "provenance": resolution["provenance"],
                            "preset": ({"id": preset["id"], "name": preset["name"], "version": preset["version"], "defaults": preset["defaults"], "copy": preset["copy"]} if preset else None)}
                if resolution["editor_defaults"]:
                    snapshot["editor_defaults"] = resolution["editor_defaults"]
                self._record_application(session, job_id, owner, preset, snapshot)
        except IntegrityError as error:
            raise PresetError("That job already exists.", 409) from error
        return job, snapshot

    def _record_application(self, session: Session, job_id: str, owner: str, preset: dict[str, Any] | None, snapshot: dict[str, Any]) -> None:
        session.add(ClipJobPresetRecord(job_id=job_id, owner_user_id=owner, preset_id=preset["id"] if preset else None, preset_version=preset["version"] if preset else None,
                                        snapshot_json=json.dumps(snapshot, sort_keys=True), created_at=_now()))

    def snapshot(self, job_id: str) -> dict[str, Any] | None:
        with self.sessions() as session:
            row = session.get(ClipJobPresetRecord, job_id)
            return json.loads(row.snapshot_json) if row else None

    # -- posting copy ---------------------------------------------------------------------------------------------
    def override(self, job_id: str) -> dict[str, Any] | None:
        with self.sessions() as session:
            row = session.get(ClipPostCopyRecord, job_id)
            return {"version": row.version, "copy": json.loads(row.copy_json), "updated_at": row.updated_at.isoformat()} if row else None

    def save_override(self, owner: str, job_id: str, expected_version: Any, values: dict[str, Any]) -> dict[str, Any]:
        """Replace this clip's posting-copy override. An empty object clears it. Never renders, selects or calls a model."""
        if isinstance(expected_version, bool) or not isinstance(expected_version, int) or expected_version < 0:
            raise PresetError("Send the version you edited from (expected_version, 0 when nothing is saved yet).")
        clean = validate_copy(values, templates=False)
        payload = json.dumps(clean, sort_keys=True)
        try:
            with self.sessions.begin() as session:
                existing = session.get(ClipPostCopyRecord, job_id)
                if existing is not None and existing.owner_user_id != owner:
                    raise PresetError("That clip does not exist.", 404)
                if expected_version == 0:
                    session.add(ClipPostCopyRecord(job_id=job_id, owner_user_id=owner, version=1, copy_json=payload, updated_at=_now()))
                    session.flush()
                else:
                    changed = session.execute(update(ClipPostCopyRecord).where(ClipPostCopyRecord.job_id == job_id, ClipPostCopyRecord.owner_user_id == owner, ClipPostCopyRecord.version == expected_version)
                                              .values(version=expected_version + 1, copy_json=payload, updated_at=_now())).rowcount
                    if changed != 1:
                        raise IntegrityError("stale", None, Exception("stale"))
        except IntegrityError as error:
            raise PresetError(f"This posting copy changed since you opened it (now version {(self.override(job_id) or {}).get('version', 0)}). Reload first.", 409) from error
        saved = self.override(job_id)
        return {"version": saved["version"], "copy": clean, "updated_at": saved["updated_at"]}

    def effective_copy(self, job_id: str, parent_job_id: str | None, generated: dict[str, Any], variables: dict[str, Any]) -> dict[str, Any]:
        """Generated copy, replaced field by field by the frozen preset template, then by this clip's own override."""
        result = {"title": generated.get("title") or "", "description": generated.get("description") or "", "tags": list(generated.get("tags") or [])}
        source = {"title": "generated", "description": "generated", "tags": "generated"}
        templates = ((self.snapshot(parent_job_id) or {}).get("preset") or {}).get("copy") if parent_job_id else None
        for field, limit in (("title", TITLE_LIMIT), ("description", DESCRIPTION_LIMIT)):
            if templates and templates.get(field):
                result[field], source[field] = render_template(templates[field], variables, limit), "preset"
        if templates and templates.get("tags"):
            result["tags"], source["tags"] = list(templates["tags"]), "preset"
        saved = self.override(job_id)
        for field in ("title", "description", "tags"):
            if saved and field in saved["copy"]:
                result[field], source[field] = saved["copy"][field], "override"
        return {**result, "sources": source, "override_version": saved["version"] if saved else 0, "copy_identity": copy_identity(result)}

    def preview_copy(self, templates: dict[str, Any], variables: dict[str, Any]) -> dict[str, Any]:
        clean = validate_copy(templates, templates=True)
        return {"title": render_template(clean["title"], variables, TITLE_LIMIT) if "title" in clean else None,
                "description": render_template(clean["description"], variables, DESCRIPTION_LIMIT) if "description" in clean else None,
                "tags": clean.get("tags")}
