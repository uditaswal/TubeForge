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
        command = [self.codex, "exec", "--skip-git-repo-check", "-s", "read-only", "--ephemeral", "-C", str(work.resolve())]
        prompt = self.prompt_for(request)
        if request.references:
            # --image takes several values, so "--" keeps the prompt from being read as one more file
            command += [f"--image={path}" for path in request.references] + ["--"]
            prompt += ("\nThe attached image(s) show the saved character design. Keep the same face, hair, costume and colours; "
                       "change only the pose, framing and setting as described.")
        result = self._run(command + [prompt], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=self.timeout, check=False)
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


SHEET_PANELS = 4          # a 2x2 grid; Codex returns at most 1672x941, so a panel is about 836x470 before upscaling
TARGET_SIZE = (1920, 1080)


def split_sheet(sheet, *, inset: float = 0.012):
    """Cut a 2x2 contact sheet into four panels (top-left, top-right, bottom-left, bottom-right).

    ``sheet`` is a Pillow image. A small inset drops the dark gutter between panels; each panel is then brought to 1920x1080 with
    Lanczos and a light unsharp mask, so the painterly look survives the 2.3x enlargement.
    """
    from PIL import Image, ImageFilter

    width, height = sheet.size
    half_w, half_h = width / 2, height / 2
    gx, gy = max(2, round(half_w * inset)), max(2, round(half_h * inset))
    panels = []
    for row in range(2):
        for column in range(2):
            box = (round(column * half_w) + (gx if column else 0), round(row * half_h) + (gy if row else 0),
                   round((column + 1) * half_w) - (0 if column else gx), round((row + 1) * half_h) - (0 if row else gy))
            panel = sheet.crop(box).convert("RGB").resize(TARGET_SIZE, Image.LANCZOS)
            panels.append(panel.filter(ImageFilter.UnsharpMask(radius=1.6, percent=60, threshold=2)))
    return panels


class SheetImageProvider(CodexImageProvider):
    """Four pictures per Codex call: one 2x2 contact sheet, cropped apart. Cuts the number of calls (and the rate limit) by 4,
    at the price of resolution (panels are upscaled) and of exact control: a bad panel means redoing the whole sheet.
    Pictures are grouped in plan order, so neighbouring scenes share a sheet and therefore a look."""
    name = "codex-sheet"

    def __init__(self, *, workers: int = 2, **kwargs) -> None:
        super().__init__(**kwargs)
        self.workers = workers

    @staticmethod
    def sheet_prompt(requests: list[ImageRequest]) -> str:
        places = ("top-left", "top-right", "bottom-left", "bottom-right")
        lines = [f"Panel {number} ({places[number - 1]}): {request.prompt}" for number, request in enumerate(requests, 1)]
        lines += [f"Panel {number} ({places[number - 1]}): any extra scene in the same style (it will be discarded)"
                  for number in range(len(requests) + 1, SHEET_PANELS + 1)]
        panels = "\n".join(lines)
        return ("Generate exactly one image with your image generation tool, at the highest resolution it supports. The image is a "
                "contact sheet of FOUR separate paintings in a 2x2 grid, each panel exactly one quarter of the canvas with a 16:9 shape, "
                "separated by a thin plain dark gutter, with no borders, frames, captions or text anywhere. Every panel uses the same "
                "painterly style, shows a different scene, and fills its panel edge to edge. Do not try to save or write any file.\n" + panels)

    def prepare(self, requests: list[ImageRequest], folder: Path) -> None:
        # A request with character references is drawn on its own (get), because a sheet cannot be shown them.
        todo = [request for request in requests if not request.references and find_existing(folder, request) is None]
        groups = [todo[start:start + SHEET_PANELS] for start in range(0, len(todo), SHEET_PANELS)]
        with ThreadPoolExecutor(max_workers=max(1, self.workers)) as pool:
            list(pool.map(lambda group: self._one_sheet(group, folder), groups))

    def _one_sheet(self, group: list[ImageRequest], folder: Path) -> None:
        from PIL import Image

        with self._lock:
            if self.calls >= self.max_images:
                return
            self.calls += 1
        folder.mkdir(parents=True, exist_ok=True)
        work = folder / f".codex-sheet-{group[0].id}"
        work.mkdir(exist_ok=True)
        try:
            result = self._run([self.codex, "exec", "--skip-git-repo-check", "-s", "read-only", "--ephemeral", "-C", str(work.resolve()),
                                self.sheet_prompt(group)], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=self.timeout, check=False)
            header = f"{result.stdout or ''}\n{result.stderr or ''}"[:4000]
            match = self._SESSION.search(header)
            pictures = sorted((self.store / match.group(1)).glob("*.png"), key=lambda p: p.stat().st_mtime) if match else []
            if not pictures:
                return
            with Image.open(pictures[-1]) as sheet:
                for request, panel in zip(group, split_sheet(sheet)):
                    target = folder / request.filename
                    pending = target.with_suffix(".part")
                    panel.save(pending, format="PNG")
                    pending.replace(target)
        finally:
            shutil.rmtree(work, ignore_errors=True)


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
    prepare = getattr(provider, "prepare", None)
    if prepare is not None:
        prepare(requests, folder)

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


class CatalogedProvider:
    """Wrap any image provider with the image library: a prompt that was already drawn is copied from the library (no new
    generation, ``last_reused`` is True so the caller does not spend budget); a new picture is added to the library with its
    prompt, so it is never paid for twice."""

    def __init__(self, inner: ImageProvider, catalog=None, *, source: str = "ai", topic: str | None = None, used_by: str | None = None) -> None:
        from tubeforge.assets.image_catalog import ImageCatalog
        self.inner, self.catalog = inner, catalog or ImageCatalog()
        self.name, self.source, self.topic, self.used_by = f"cataloged-{getattr(inner, 'name', 'provider')}", source, topic, used_by
        self.last_reused = False
        self.reused = 0

    def prepare(self, requests: list[ImageRequest], folder: Path) -> None:
        """Let a batching provider draw only what the library does not already hold."""
        from tubeforge.assets.image_catalog import prompt_hash
        prepare = getattr(self.inner, "prepare", None)
        if prepare is not None:
            model = getattr(self.inner, "name", None)
            prepare([r for r in requests if not self.catalog.get_by_prompt_hash(prompt_hash(r.prompt, model))], folder)

    def get(self, request: ImageRequest, folder: Path) -> Path:
        import shutil

        from dataclasses import replace
        from tubeforge.assets.image_catalog import design_prompt, design_references, prompt_hash
        prompt, designs = design_prompt(request.prompt, self.catalog)
        if prompt != request.prompt and "Character designs (preserve these fixed traits):" not in request.prompt:
            request = replace(request, prompt=prompt)
        references = design_references(designs, self.catalog)
        if references:
            request = replace(request, references=references)
        self.last_reused = False
        existing = find_existing(folder, request)
        model = getattr(self.inner, "name", None)
        digest = prompt_hash(request.prompt, model)
        if existing is None:
            hit = self.catalog.get_by_prompt_hash(digest)
            source = self.catalog.abs_path(hit) if hit else None
            if hit and source and source.is_file():
                folder.mkdir(parents=True, exist_ok=True)
                target = folder / f"{request.id}{source.suffix}"
                shutil.copyfile(source, target)
                self.last_reused, self.reused = True, self.reused + 1
                if self.used_by:
                    self.catalog.mark_used(hit.sha256, self.used_by)
                return target
        path = existing or self.inner.get(request, folder)
        record, _ = self.catalog.add(path, {"source": self.source, "provider": model, "model": model, "prompt": request.prompt,
                                            "topic": self.topic, "category": self.topic or (designs[0]["category"] if designs else "other"),
                                            "character": ", ".join(d["name"] for d in designs) or None,
                                            "used_by": [self.used_by] if self.used_by else []})
        return path
