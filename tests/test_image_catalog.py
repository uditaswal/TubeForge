"""Image library: idempotent add, prompt reuse, filters, used_by, CLI import (no network, no provider)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

from tubeforge.assets.image_catalog import ImageCatalog, prompt_hash

ROOT = Path(__file__).resolve().parents[1]


def make(path: Path, colour=(200, 30, 30), size=(40, 30)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


def test_add_is_idempotent_and_fills_missing_metadata(tmp_path):
    catalog = ImageCatalog(tmp_path / "lib")
    source = make(tmp_path / "a.png")
    record, created = catalog.add(source, {"source": "ai", "provider": "x", "tags": "River, Ganga"})
    assert created and record.width == 40 and record.height == 30 and record.tags == ["river", "ganga"]
    assert (catalog.root / record.path).is_file() and record.path.startswith(record.sha256[:2] + "/")
    again, created = catalog.add(make(tmp_path / "copy.png"), {"source": "ai", "prompt": "A river at dawn", "provider": "other", "tags": ["dawn"]})
    assert not created and again.sha256 == record.sha256 and catalog.count() == 1
    assert again.prompt == "A river at dawn" and again.provider == "x"  # existing value kept, gap filled
    assert again.tags == ["river", "ganga", "dawn"]


def test_prompt_hash_reuse_and_find(tmp_path):
    catalog = ImageCatalog(tmp_path / "lib")
    ai, _ = catalog.add(make(tmp_path / "a.png"), {"source": "ai", "prompt": "Krishna  and Arjun", "model": "m1", "topic": "Gita", "tags": "gita"})
    stock, _ = catalog.add(make(tmp_path / "b.png", (1, 2, 3)), {"source": "stock", "search_query": "mountain", "licence": "CC0", "creator": "Pat"})
    assert catalog.get_by_prompt_hash(prompt_hash("krishna and arjun", "m1")).sha256 == ai.sha256
    assert catalog.get_by_prompt_hash(prompt_hash("something new", "m1")) is None
    assert [r.sha256 for r in catalog.find(source="stock")] == [stock.sha256]
    assert [r.sha256 for r in catalog.find("krishna")] == [ai.sha256]
    assert [r.sha256 for r in catalog.find(tags="gita")] == [ai.sha256]
    assert [r.sha256 for r in catalog.find("cc0 pat")] == [stock.sha256]
    assert catalog.find("nothing like this") == []
    with pytest.raises(ValueError):
        catalog.add(tmp_path / "missing.png")
    with pytest.raises(ValueError):
        catalog.add(make(tmp_path / "c.png"), {"source": "bogus"})


def test_mark_used_and_thumbnail(tmp_path):
    catalog = ImageCatalog(tmp_path / "lib")
    record, _ = catalog.add(make(tmp_path / "a.png", size=(800, 600)), {"source": "upload"})
    assert catalog.mark_used(record.sha256, "job-1").used_by == ["job-1"]
    assert catalog.mark_used(record.sha256, "job-1").used_by == ["job-1"]
    assert catalog.get(record.sha256).used_by == ["job-1"]
    assert catalog.mark_used("0" * 64, "job") is None
    thumb = catalog.thumbnail(record.sha256)
    with Image.open(thumb) as image:
        assert max(image.size) <= 320
    assert catalog.get("../../etc/passwd") is None


def test_cli_import_dir_uses_manifest_prompts_only(tmp_path):
    folder = tmp_path / "stills"
    make(folder / "01.png", (9, 9, 9))
    make(folder / "02.png", (8, 8, 8))
    (tmp_path / "manifest.json").write_text(json.dumps({"images": [{"file": "01.png", "prompt": "a dawn river"}]}))
    lib = tmp_path / "lib"
    cmd = [sys.executable, str(ROOT / "scripts" / "asset_catalog.py"), "--root", str(lib)]
    out = subprocess.run([*cmd, "import-dir", str(folder), "--source", "ai", "--topic", "ganga"], check=True, capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "src")}).stdout
    assert "2 images: 2 added, 0 already present, 1 matched" in out
    again = subprocess.run([*cmd, "import-dir", str(folder)], check=True, capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "src")}).stdout
    assert "0 added, 2 already present" in again
    catalog = ImageCatalog(lib)
    prompts = sorted(r.prompt or "" for r in catalog.find())
    assert prompts == ["", "a dawn river"]  # nothing invented for the image without a manifest entry


def test_cataloged_provider_reuses_a_drawn_prompt_without_generating(tmp_path):
    from tubeforge.assets.image_catalog import ImageCatalog
    from tubeforge.docu.images import CatalogedProvider
    from tubeforge.docu.storyboard import ImageRequest
    from PIL import Image

    class Inner:
        name = "fake"
        calls = 0
        def get(self, request, folder):
            Inner.calls += 1
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f"{request.id}.png"
            Image.new("RGB", (64, 64), "red").save(path)
            path.write_bytes(path.read_bytes() + b"0" * 2000)
            return path

    provider = CatalogedProvider(Inner(), ImageCatalog(tmp_path / "lib"), used_by="job-1")
    request = ImageRequest(id="scene01", kind="scene", prompt="Shantanu by the Ganga", digest="d", filename="scene01.png")
    first = provider.get(request, tmp_path / "a")
    assert Inner.calls == 1 and provider.last_reused is False and first.is_file()
    second = provider.get(ImageRequest(id="scene05", kind="scene", prompt="  shantanu BY the ganga ", digest="d", filename="scene05.png"), tmp_path / "b")
    assert Inner.calls == 1 and provider.last_reused is True and second.is_file()
