"""Image checklist and manifest: the prompts every image provider receives, built from the plan so the style never drifts."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .schema import DocuPlan, ImageSpec

NEGATIVE = "no text, no letters, no captions, no watermark, no logos, no modern objects unless the scene needs them"
ASPECT = "wide 16:9 landscape composition, subject kept inside the central 80% so slow pans do not cut it off"


@dataclass(frozen=True)
class ImageRequest:
    id: str
    kind: str
    prompt: str          # the full prompt: style + subject + framing + negative
    digest: str          # changes when the style or subject changes, so stale files are not reused
    filename: str


def full_prompt(plan: DocuPlan, image: ImageSpec) -> str:
    return f"{plan.style.prompt.strip()} {image.prompt.strip()} {ASPECT}. {NEGATIVE}."


def requests(plan: DocuPlan) -> list[ImageRequest]:
    out = []
    for image in plan.images:
        prompt = full_prompt(plan, image)
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]
        out.append(ImageRequest(image.id, image.kind, prompt, digest, f"{image.id}.png"))
    return out


def checklist_markdown(plan: DocuPlan) -> str:
    """The list the operator can paste into Gemini or ChatGPT, one numbered prompt per image."""
    lines = [f"# Images for: {plan.title}", "", f"Style: {plan.style.name}. Save each file with the name shown. No text in any image.", ""]
    for number, request in enumerate(requests(plan), 1):
        lines += [f"{number}. `{request.filename}` ({request.kind})", f"   {request.prompt}", ""]
    return "\n".join(lines)


def write_manifest(plan: DocuPlan, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "image-requests.json"
    path.write_text(json.dumps([r.__dict__ for r in requests(plan)], indent=2) + "\n", encoding="utf-8")
    (folder / "CHECKLIST.md").write_text(checklist_markdown(plan), encoding="utf-8")
    return path
