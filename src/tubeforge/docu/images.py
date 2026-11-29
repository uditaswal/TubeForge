"""Image providers. All three return a path to a real image file per request; none is called unless the run asks for it.

* ``FolderProvider``  - the operator generated the files (Gemini, ChatGPT) and dropped them in a folder, named ``<id>.png``.
* ``CodexImageProvider`` - runs ``codex exec`` once per image. It costs Codex usage, so it is only built when asked and it
  stops at ``max_images``. Whether this Codex build can generate images is learned from the first call, never assumed.
* ``PlaceholderProvider`` - a flat labelled card for dry runs of the whole pipeline. Never publishable: it says so on the pixels.
"""
from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from .storyboard import ImageRequest

IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp")


class ImageError(RuntimeError):
    pass


class ImageProvider(Protocol):
    name: str

    def get(self, request: ImageRequest, folder: Path) -> Path:
        """Return the image for ``request`` inside ``folder``; raise ImageError when it cannot."""


def find_existing(folder: Path, request: ImageRequest) -> Path | None:
    for suffix in IMAGE_SUFFIXES:
        candidate = folder / f"{request.id}{suffix}"
        if candidate.is_file() and candidate.stat().st_size > 1024:
            return candidate
    return None


class FolderProvider:
    name = "folder"

    def get(self, request: ImageRequest, folder: Path) -> Path:
        found = find_existing(folder, request)
        if found is None:
            raise ImageError(f"{request.filename} is not in {folder} yet")
        return found


class CodexImageProvider:
    name = "codex"

    def __init__(self, *, codex: str = "codex", max_images: int = 12, timeout: float = 600.0,
                 run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> None:
        self.codex, self.max_images, self.timeout, self._run = codex, max_images, timeout, run
        self.calls = 0

    def prompt_for(self, request: ImageRequest, target: Path) -> str:
        return ("Generate exactly one image with your image generation tool and save it as a PNG at this exact path: "
                f"{target}\nDo not write any other file. Do not add text to the image.\nImage description: {request.prompt}")

    def get(self, request: ImageRequest, folder: Path) -> Path:
        existing = find_existing(folder, request)
        if existing is not None:
            return existing
        if self.calls >= self.max_images:
            raise ImageError(f"Codex image budget of {self.max_images} reached; raise it deliberately")
        folder.mkdir(parents=True, exist_ok=True)
        target = (folder / request.filename).resolve()
        self.calls += 1
        result = self._run([self.codex, "exec", "--skip-git-repo-check", "-s", "workspace-write", "-C", str(folder.resolve()),
                            "--ephemeral", self.prompt_for(request, target)],
                           capture_output=True, text=True, timeout=self.timeout, check=False)
        found = find_existing(folder, request)
        if result.returncode != 0 or found is None:
            raise ImageError(f"codex produced no image for {request.id}: exit {result.returncode}: {(result.stderr or result.stdout)[-300:]}")
        return found


class PlaceholderProvider:
    name = "placeholder"

    def get(self, request: ImageRequest, folder: Path) -> Path:
        existing = find_existing(folder, request)
        if existing is not None:
            return existing
        folder.mkdir(parents=True, exist_ok=True)
        from PIL import Image, ImageDraw   # imported here: the other providers need no Pillow

        shade = int(request.digest[:2], 16) % 60 + 30
        image = Image.new("RGB", (1920, 1080), (shade, shade + 15, shade + 35))
        draw = ImageDraw.Draw(image)
        draw.rectangle((40, 40, 1880, 1040), outline=(200, 200, 200), width=4)
        draw.text((90, 90), f"PLACEHOLDER {request.id} ({request.kind}) - not publishable", fill=(240, 240, 240))
        for row, start in enumerate(range(0, min(len(request.prompt), 600), 90)):
            draw.text((90, 160 + row * 28), request.prompt[start:start + 90], fill=(190, 190, 190))
        target = folder / request.filename
        image.save(target)
        target.with_suffix(".placeholder").write_text("placeholder card: never publish\n", encoding="utf-8")
        return target


def collect(requests: list[ImageRequest], provider: ImageProvider, folder: Path) -> tuple[dict[str, Path], dict[str, str]]:
    """Ask for every image. Returns (id -> path, id -> reason it is missing); a missing image never aborts the others."""
    got: dict[str, Path] = {}
    missing: dict[str, str] = {}
    for request in requests:
        try:
            got[request.id] = provider.get(request, folder)
        except ImageError as error:
            missing[request.id] = str(error)
    return got, missing


def is_placeholder(path: Path) -> bool:
    return path.with_suffix(".placeholder").exists()
