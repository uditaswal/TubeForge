"""Draw a few Codex accent pictures for a tech Short (hard cap on calls). Usage: gen_art.py OUT_DIR   (needs the codex CLI signed in)"""
import hashlib, sys
from pathlib import Path
from tubeforge.assets.image_catalog import ImageCatalog
from tubeforge.docu.images import CatalogedProvider, CodexImageProvider
from tubeforge.docu.storyboard import ImageRequest

STYLE = ("Premium dark-mode tech illustration, deep navy background, crisp neon teal and coral-red accent light, soft volumetric glow, subtle depth of field, "
         "clean 3D-rendered isometric look, cinematic lighting. Tall vertical 9:16 composition, large calm empty space in the lower third. No text, no letters, no logos, no watermarks.")
ART = {
 "hook": "A glowing coral-red digital key card (a JWT login token) floating out of an open laptop browser window, being pulled away by thin red data threads toward a dark shadowy hooded silhouette in the distance.",
 "vault": "A sealed teal-lit steel vault door shaped like a cookie, with a glowing padlock, protecting a small glowing key card inside; faint red scripts bounce off the door and cannot reach the key.",
 "close": "A single glowing key card resting on a desk next to a laptop at night, with many faint ghostly hands and code fragments reaching toward it from the dark edges of the frame.",
}
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
cat = ImageCatalog()
prov = CatalogedProvider(CodexImageProvider(max_images=3), cat, topic="tech-short", used_by="jwt-localstorage")
for k, v in ART.items():
    prompt = f"{STYLE} Scene: {v}"
    r = ImageRequest(k, "scene", prompt, hashlib.sha256(prompt.encode()).hexdigest(), f"{k}.png")
    p = prov.get(r, out)
    print(k, p, "reused" if prov.last_reused else "drawn", flush=True)
