# Image library

Every AI-generated, downloaded stock or uploaded image is saved once, catalogued and reusable, so a picture that
already exists is never paid for again. Status: **IMPLEMENTED** (catalogue, CLI, read-only dashboard page); the
Illustrated Cuts stills use it (see "Wired"); other generators do not yet.

- Code: `src/tubeforge/assets/image_catalog.py` (imports nothing from the pipeline). CLI: `scripts/asset_catalog.py`
  (each subcommand is documented in its docstring). Page: `/library/images` ("Images" in the System nav group),
  `src/tubeforge/api/image_library.py`.
- Storage: `data/library/images/<sha256[:2]>/<sha256>.<ext>` plus `index.sqlite3` in the same folder (stdlib sqlite3,
  WAL, one table; no Alembic migration, so it works from the CLI without the dashboard database). Thumbnails are built
  lazily into `.thumbs/`. Override the root with `TUBEFORGE_IMAGE_LIBRARY`. `data/` is not committed.
- Fields: sha256, path, width, height, source (`ai`/`stock`/`upload`), provider, model, prompt, prompt_hash,
  search_query, source_url, licence, creator, attribution, tags, topic, created_at, used_by, original_name.

## Reuse before generating
```python
from tubeforge.assets.image_catalog import ImageCatalog, prompt_hash
catalog = ImageCatalog()
hit = catalog.get_by_prompt_hash(prompt_hash(prompt, model))   # None -> generate, then catalog.add(path, {...})
catalog.mark_used(hit.sha256, job_id)
```
`add` is idempotent by sha256: the same bytes return the existing record and only fill metadata that was missing.
Prompt hashes ignore case and spacing and are scoped to the model you pass. Stock images should carry licence,
creator, attribution and source URL so credits can be produced later.

## CLI
`PYTHONPATH=src python scripts/asset_catalog.py import-dir <dir> --source ai [--prompt-from manifest]` then `list`,
`find <text> --tags a,b --source ai`, `show <sha-prefix>`, `prompt-lookup "<prompt>"`, `mark-used`, `export-json`.
`import-dir` only records prompts found in a manifest (`manifest.json`, `prompts.json`, `scenes.json` in the folder or
its parent, matching file name or stem); it never invents one.

## Dashboard
Read-only thumbnail grid with source badge, search and source filter; click or press Enter for the full image,
prompt, licence, creator and attribution. Files are served only by 64-hex sha256 through authenticated endpoints
(`/api/library/images`, `/{sha}`, `/{sha}/thumb`, `/{sha}/file`); no client path reaches the filesystem. A running
dashboard needs a restart to show the page (`scripts/restart_stack.sh`).

## Wired
`scripts/illustrated_stills.py` draws through `docu.images.CatalogedProvider`: a prompt already in the library is copied
from it (no generation, no budget spent, logged as "reused from the image library"); a new picture is added with its prompt,
provider and the job id in `used_by`. Not yet wired: the Gemini still generator and the Pixabay/Openverse downloads. The
existing stills were imported without prompts because their manifests held none, so they are not found by prompt.


### Media library and character designs

The Media library at `/library/images` filters saved images, clips, and registered Generations final videos by type and category. Categories for existing records are inferred from their topic, tags, or filename; uncategorized items are Other. Finals link to their registered artifact and are not copied into the image library.

Save a character design on the page using its name, category, description, fixed traits (one per line), and the SHA-256 identifiers of reference images already in the library. Pick an existing name to edit it. The saved design is included in the cutout writer's `ART_BRIEF` and matched by name in illustrated, documentary, and series image prompts; cataloged images record the prompt, matching characters, category, and creation date. Reference hashes identify existing images; they do not by themselves attach images to a provider request. Designs are stored in the local media catalog.
