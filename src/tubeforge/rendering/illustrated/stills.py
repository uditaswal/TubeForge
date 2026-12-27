"""One still per scene through the existing docu image providers. No call is made unless the run asks for it."""
from __future__ import annotations

import hashlib
from pathlib import Path

from tubeforge.docu.images import ImageError, ImageProvider, collect, find_existing
from tubeforge.docu.storyboard import ImageRequest

from .schema import IllustratedPlan


class _Budget:
    """Caps how many images may be newly produced, whatever the provider (Codex also enforces its own max_images)."""

    def __init__(self, inner: ImageProvider, limit: int) -> None:
        self.inner, self.limit, self.used = inner, limit, 0
        self.name = inner.name

    def prepare(self, requests, folder):
        prepare = getattr(self.inner, "prepare", None)
        if prepare is not None:
            prepare(requests, folder)

    def get(self, request: ImageRequest, folder: Path) -> Path:
        if find_existing(folder, request) is None:
            if self.used >= self.limit:
                raise ImageError(f"image budget of {self.limit} reached")
            self.used += 1
        return self.inner.get(request, folder)


def scene_requests(plan: IllustratedPlan) -> list[ImageRequest]:
    out = []
    for number, scene in enumerate(plan.scenes, 1):
        from tubeforge.assets.image_catalog import design_prompt, design_references
        prompt, designs = design_prompt(scene.image_prompt)
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:12]
        ident = f"scene{number:02d}"
        out.append(ImageRequest(ident, "scene", prompt, digest, f"{ident}.png", design_references(designs)))
    return out


def collect_stills(plan: IllustratedPlan, folder: Path, provider: ImageProvider, max_images: int | None = None) -> list[Path]:
    """Return one image path per scene, in scene order. Raises ImageError naming every scene that could not be produced."""
    folder = Path(folder)
    requests = scene_requests(plan)
    if max_images is not None:
        if hasattr(provider, "max_images"):
            provider.max_images = min(provider.max_images, max_images)
        provider = _Budget(provider, max_images)
    got, missing = collect(requests, provider, folder)
    if missing:
        raise ImageError("; ".join(f"{key}: {reason}" for key, reason in missing.items()))
    return [got[request.id] for request in requests]
