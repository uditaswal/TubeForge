"""Image checklist and manifest: the prompts every image provider receives, built from the plan so the style never drifts."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from .schema import DocuPlan, ImageSpec

NEGATIVE = "no text, no letters, no captions, no watermark, no logos, no modern objects unless the scene needs them"
ASPECTS = {
    "landscape": "wide 16:9 landscape composition, subject kept inside the central 80% so slow pans do not cut it off",
    "portrait": "tall 9:16 vertical portrait composition for a phone, subject kept inside the central 70% so slow pans and zooms do not cut it off",
}
ASPECT = ASPECTS["landscape"]


@dataclass(frozen=True)
class ImageRequest:
    id: str
    kind: str
    prompt: str          # the full prompt: style + subject + framing + negative
    digest: str          # changes when the style or subject changes, so stale files are not reused
    filename: str
    references: tuple[str, ...] = ()  # saved character-design pictures the image tool must be shown


def full_prompt(plan: DocuPlan, image: ImageSpec, aspect: str = "landscape") -> str:
    from tubeforge.assets.image_catalog import design_prompt
    return design_prompt(f"{plan.style.prompt.strip()} {image.prompt.strip()} {ASPECTS[aspect]}. {NEGATIVE}.")[0]


def requests(plan: DocuPlan, aspect: str = "landscape") -> list[ImageRequest]:
    from tubeforge.assets.image_catalog import design_references, matching_designs
    out = []
    for image in plan.images:
        prompt = full_prompt(plan, image, aspect)
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]
        references = design_references(matching_designs(prompt))
        out.append(ImageRequest(image.id, image.kind, prompt, digest, f"{image.id}.png", references))
    return out


def checklist_markdown(plan: DocuPlan, aspect: str = "landscape") -> str:
    """The list the operator can paste into Gemini or ChatGPT, one numbered prompt per image."""
    lines = [f"# Images for: {plan.title}", "", f"Style: {plan.style.name}. Save each file with the name shown. No text in any image.", ""]
    for number, request in enumerate(requests(plan, aspect), 1):
        lines += [f"{number}. `{request.filename}` ({request.kind})", f"   {request.prompt}", ""]
    return "\n".join(lines)


def write_manifest(plan: DocuPlan, folder: Path, aspect: str = "landscape") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "image-requests.json"
    path.write_text(json.dumps([r.__dict__ for r in requests(plan, aspect)], indent=2) + "\n", encoding="utf-8")
    (folder / "CHECKLIST.md").write_text(checklist_markdown(plan, aspect), encoding="utf-8")
    return path
