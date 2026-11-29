"""Image providers. All three return a path to a real image file per request; none is called unless the run asks for it.

* ``FolderProvider``  - the operator generated the files (Gemini, ChatGPT) and dropped them in a folder, named ``<id>.png``.
* ``CodexImageProvider`` - runs ``codex exec`` once per image. It costs Codex usage, so it is only built when asked and it
  stops at ``max_images``. Whether this Codex build can generate images is learned from the first call, never assumed.
* ``PlaceholderProvider`` - a flat labelled card for dry runs of the whole pipeline. Never publishable: it says so on the pixels.
"""
from __future__ import annotations

import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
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
    """Codex's image tool returns the picture to the model but this sandbox cannot pass it as a shell argument, so the tool's
    own copy is taken instead: Codex stores every generated image in ``~/.codex/generated_images/<session id>/`` (measured on
    codex-cli 0.172.0). The session id is printed in the run header."""
    name = "codex"
    _SESSION = re.compile(r"session id:\s*([0-9a-f-]{20,})")

    def __init__(self, *, codex: str = "codex", max_images: int = 12, timeout: float = 600.0,
                 run: Callable[..., subprocess.CompletedProcess] = subprocess.run, store: Path | None = None) -> None:
        self.codex, self.max_images, self.timeout, self._run = codex, max_images, timeout, run
        self.store = store or Path.home() / ".codex" / "generated_images"
        self.calls = 0
        self._lock = threading.Lock()

    @staticmethod
    def prompt_for(request: ImageRequest) -> str:
        return ("Generate exactly one image with your image generation tool. Do not try to save, copy or write any file, and do "
                f"not add text to the image.\nImage description: {request.prompt}")

    def get(self, request: ImageRequest, folder: Path) -> Path:
        existing = find_existing(folder, request)
        if existing is not None:
            return existing
        with self._lock:
            if self.calls >= self.max_images:
                raise ImageError(f"Codex image budget of {self.max_images} reached; raise it deliberately")
            self.calls += 1
        folder.mkdir(parents=True, exist_ok=True)
        work = folder / f".codex-{request.id}"
        work.mkdir(exist_ok=True)
        result = self._run([self.codex, "exec", "--skip-git-repo-check", "-s", "read-only", "--ephemeral", "-C", str(work.resolve()),
                            self.prompt_for(request)], capture_output=True, text=True, timeout=self.timeout, check=False)
        shutil.rmtree(work, ignore_errors=True)
        header = f"{result.stdout or ''}\n{result.stderr or ''}"[:4000]
        match = self._SESSION.search(header)
        pictures = sorted((self.store / match.group(1)).glob("*.png"), key=lambda p: p.stat().st_mtime) if match else []
        if not pictures:
            raise ImageError(f"codex made no image for {request.id}: exit {result.returncode}: {header[-200:]}")
        target = folder / request.filename
        pending = target.with_suffix(".part")
        shutil.copyfile(pictures[-1], pending)
        pending.replace(target)
        return target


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


def collect(requests: list[ImageRequest], provider: ImageProvider, folder: Path, *, workers: int = 1,
            log: Callable[[str], None] = lambda message: None) -> tuple[dict[str, Path], dict[str, str]]:
    """Ask for every image. Returns (id -> path, id -> reason it is missing); a missing image never aborts the others."""
    got: dict[str, Path] = {}
    missing: dict[str, str] = {}

    def one(request: ImageRequest) -> None:
        try:
            got[request.id] = provider.get(request, folder)
            log(f"image {request.id} ok ({len(got)}/{len(requests)})")
        except ImageError as error:
            missing[request.id] = str(error)
            log(f"image {request.id} failed: {error}")

    if workers <= 1:
        for request in requests:
            one(request)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(one, requests))
    return got, {key: missing[key] for key in sorted(missing)}


def is_placeholder(path: Path) -> bool:
    return path.with_suffix(".placeholder").exists()
