"""Veo 3.1 reference render of the same three stills, authorised with the gcloud login token. usage: veo_compare.py OUTDIR shot1|shot2|shot3..."""
import os, subprocess, sys, shutil
from pathlib import Path
os.environ.setdefault("TUBEFORGE_VERTEX_VEO_PROJECT", "tubeforge-prod-2026")
os.environ["TUBEFORGE_VERTEX_VEO_KEY"] = "unused-replaced-by-bearer-token"
os.environ.pop("TUBEFORGE_VERTEX_VEO_SA_JSON", None)
from tubeforge.providers.media.vertex_veo import VertexVeoClient, VeoRequest, urllib_transport

def transport(url, headers, body, timeout):
    token = subprocess.check_output([os.path.expanduser("~/.local/bin/gcloud"), "auth", "print-access-token"], text=True).strip()
    headers = {k: v for k, v in headers.items() if k != "x-goog-api-key"} | {"authorization": f"Bearer {token}"}
    return urllib_transport(url, headers, body, timeout)

STYLE = "Static camera, Indian TV drama, warm luxury living room at night, natural blinking and breathing, photorealistic. No music, no subtitles, no on-screen text. "
SHOTS = {
    "shot1": ("wide", 'The standing woman in the black saree and glasses says in Hindi, hurt and quiet: "आज फिर इतनी देर कर दी?" The seated man looks up at her with his mouth closed, his fingers shifting.'),
    "shot2": ("her", 'Close-up. The woman, keeping her black glasses and earrings on, says in Hindi with a trembling voice: "एक फ़ोन तक नहीं किया... मैं कितना डर गई थी।"'),
    "shot3": ("him2", 'Close-up. The man looks up and speaks in Hindi, low and guilty: "नौकरी चली गई, मीरा... तुम्हें कैसे बताता?" Tears in his eyes.'),
}
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
client = VertexVeoClient(out / "cache", transport=transport, cap_seconds=lambda: int(os.environ.get("VEO_CAP", "12")), max_polls=180)
for shot in sys.argv[2:]:
    still, prompt = SHOTS[shot]
    result = client.generate(VeoRequest(image_path=out.parent / "stills" / f"{still}.png", prompt=STYLE + prompt, duration_seconds=4,
                                        resolution="1080p", generate_audio=True, model="veo-3.1-generate-001"))
    shutil.copy(result.mp4_path, out / f"veo_{shot}.mp4")
    print(shot, "billed_seconds", result.billed_seconds, flush=True)
