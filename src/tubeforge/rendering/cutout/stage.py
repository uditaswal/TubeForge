"""Frame composition for one scene of a Kahani plan from the cast library. Pure Pillow, deterministic, no model call.

The plan says who is in the scene (character, position, pose), where and when (place, time of day), which props and which beats fire on
which word; this module turns that into pictures. Hanuman has two special sequences that the plan's own vocabulary implies: a journey
scene is a flight, and a battle scene with ``raise_sword`` is the lift of the mountain (after which later scenes carry it).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFilter

from tubeforge.rendering.cutout.library import Library, Pose

W, H = 720, 1280                       # internal frame; the renderer scales to the delivery size
GROUND = 1020                          # y of the characters' feet
ease = lambda t: t * t * (3 - 2 * t)
clamp = lambda t, lo=0.0, hi=1.0: max(lo, min(hi, t))
X = {"left": 0.30, "centre": 0.50, "right": 0.70, "background": 0.50}
HEIGHT = {"stand": 0.58, "point": 0.58, "kneel": 0.50, "crouch_lift": 0.50, "raise_mountain": 0.64, "fly": 0.34, "fly_mountain": 0.40}
CAPTION_BAND = (1037, 1110)            # y range the phrase captions occupy; no figure may reach into it
GRADE = {"dawn": ((255, 170, 90), 0.16), "dusk": ((255, 110, 80), 0.20), "day": ((255, 255, 255), 0.0), "night": ((20, 30, 70), 0.0)}


@dataclass
class SceneState:
    carrying: bool = False             # Hanuman holds the mountain from the lift scene on


@dataclass
class Layer:
    pose: Pose
    image: Image.Image
    x: float
    bottom: float
    flip: bool
    height: float
    wanted_pose: str = "stand"
    wanted_expression: str = "calm"


@dataclass
class SceneSetup:
    index: int
    duration: float
    background: Image.Image            # already scaled to cover the frame with room to move
    layers: list[Layer] = field(default_factory=list)
    mode: str = "idle"                 # idle | fly | lift
    template: str = "hero_entry"
    time_of_day: str = "night"
    props: tuple[str, ...] = ()
    beats: list[tuple[float, str, str | None]] = field(default_factory=list)   # (seconds into the scene, action, label)
    lying: bool = False
    carrying: bool = False             # the mountain is in Hanuman's hands in this scene (the lift and every later scene)


MIN_ASPECT = 0.66                      # width / height of the narrowest background the camera can move over without leaving it


def cover(image: Image.Image, scale: float = 1.25) -> Image.Image:
    """Prepare a background for the camera. A panel taller and narrower than ``MIN_ASPECT`` is first cropped (keeping more of the lower part,
    where the ground is) so a zoomed crop can never run off its side; it is then scaled to 1.25 frame heights."""
    if image.width / image.height < MIN_ASPECT:
        height = round(image.width / MIN_ASPECT)
        top = round((image.height - height) * 0.6)
        image = image.crop((0, top, image.width, top + height))
    factor = max(H * scale / image.height, W * 1.4 / image.width)
    return image.resize((round(image.width * factor), round(image.height * factor)), Image.LANCZOS)


def camera(background: Image.Image, zoom: float, pan: float, tilt: float = 0.5) -> Image.Image:
    h = background.height / zoom
    w = h * W / H
    x0 = (background.width - w) * clamp(pan)
    y0 = (background.height - h) * clamp(tilt)
    return background.crop((round(x0), round(y0), round(x0 + w), round(y0 + h))).resize((W, H), Image.BILINEAR).convert("RGBA")


def place(canvas: Image.Image, image: Image.Image, cx: float, bottom: float, *, alpha: float = 1.0, rotation: float = 0.0, sy: float = 1.0, flip: bool = False) -> None:
    if flip:
        image = image.transpose(Image.FLIP_LEFT_RIGHT)
    if sy != 1.0:
        image = image.resize((image.width, max(1, round(image.height * sy))), Image.BILINEAR)
    if rotation:
        image = image.rotate(rotation, Image.BICUBIC, expand=True)
    if alpha < 1:
        image = image.copy()
        image.putalpha(image.getchannel("A").point(lambda v: int(v * alpha)))
    canvas.alpha_composite(image, (round(cx - image.width / 2), round(bottom - image.height)))


def blob(canvas: Image.Image, cx: float, cy: float, rx: float, ry: float, color: tuple[int, int, int], strength: float) -> None:
    """A soft glow, drawn at a quarter of the resolution and enlarged."""
    s = 4
    mask = Image.new("L", (W // s, H // s), 0)
    ImageDraw.Draw(mask).ellipse(((cx - rx) / s, (cy - ry) / s, (cx + rx) / s, (cy + ry) / s), fill=int(clamp(strength) * 255))
    mask = mask.filter(ImageFilter.GaussianBlur(max(3, rx / s / 2.5))).resize((W, H), Image.BILINEAR)
    layer = Image.new("RGBA", (W, H), color + (255,))
    layer.putalpha(mask)
    canvas.alpha_composite(layer)


def shadow(canvas: Image.Image, cx: float, width: float, y: float = GROUND, strength: float = 1.0) -> None:
    s = 4
    mask = Image.new("L", (W // s, H // s), 0)
    ImageDraw.Draw(mask).ellipse(((cx - width / 2) / s, (y - 12) / s, (cx + width / 2) / s, (y + 14) / s), fill=int(100 * strength))
    mask = mask.filter(ImageFilter.GaussianBlur(3)).resize((W, H), Image.BILINEAR)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 255))
    layer.putalpha(mask)
    canvas.alpha_composite(layer)


def tint(canvas: Image.Image, color: tuple[int, int, int], amount: float) -> None:
    if amount > 0.003:
        canvas.alpha_composite(Image.new("RGBA", (W, H), color + (int(255 * clamp(amount)),)))


_FOG: Image.Image | None = None


def fog(canvas: Image.Image, t: float, strength: float, speed: float = 30, y: float = 0.72) -> None:
    global _FOG
    if _FOG is None:
        rng = random.Random(3)
        noise = Image.new("L", (90, 40))
        noise.putdata([int(rng.random() * 255) for _ in range(90 * 40)])
        _FOG = noise.filter(ImageFilter.GaussianBlur(3)).resize((1440, 320), Image.BICUBIC).point(lambda v: int(clamp((v - 90) / 80) * 255))
    fade = Image.new("L", (W, 320))
    fade.putdata([int(255 * math.sin(math.pi * (i // W) / 319) ** 1.5) for i in range(W * 320)])
    offset = int(t * speed) % 720
    band = _FOG.crop((offset, 0, offset + W, 320))
    band = Image.composite(band, Image.new("L", band.size, 0), fade).point(lambda v: int(v * strength))
    layer = Image.new("RGBA", (W, 320), (205, 215, 235, 255))
    layer.putalpha(band)
    canvas.alpha_composite(layer, (0, round(H * y) - 160))


def sparkles(canvas: Image.Image, t: float, cx: float, y: float, spread: float, count: int, color: tuple[int, int, int], strength: float, rise: float = 260, seed: int = 5) -> None:
    rng = random.Random(seed)
    for _ in range(count):
        life = (t * 0.35 + rng.random()) % 1.0
        px = cx + rng.uniform(-spread, spread) + math.sin(t * 2 + rng.random() * 6) * 14
        py = y - life * rise * rng.uniform(0.6, 1.2)
        radius = rng.uniform(2, 5)
        dot = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
        ImageDraw.Draw(dot).ellipse((12 - radius, 12 - radius, 12 + radius, 12 + radius), fill=color + (int(255 * clamp(strength) * math.sin(life * math.pi)),))
        canvas.alpha_composite(dot.filter(ImageFilter.GaussianBlur(1.6)), (round(px) - 12, round(py) - 12))


def breathe(t: float, rate: float = 0.85, amount: float = 0.007) -> float:
    return 1 + amount * math.sin(t * 2 * math.pi * rate)


def _fitted(image: Image.Image, height: float, max_width: float) -> Image.Image:
    scale = min(height / image.height, max_width / image.width)
    return image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))), Image.LANCZOS)


def build_setup(index: int, scene, duration: float, library: Library, state: SceneState, beat_times: list[tuple[float, str, str | None]]) -> SceneSetup:
    """Resolve one plan scene to library assets and a mode. Updates ``state`` (the mountain is carried after the lift)."""
    setup = SceneSetup(index=index, duration=duration, background=cover(library.background(library.background_key(scene.setting.place, scene.setting.time_of_day))),
                       template=scene.template, time_of_day=scene.setting.time_of_day, props=tuple(scene.props), beats=beat_times)
    members = list(scene.cast)
    hanuman = next((m for m in members if m.character_id == "hanuman"), None)
    lying = [m for m in members if m.pose == "lie"]
    setup.lying = bool(lying) and len(lying) == len(members)

    def layer(pose: Pose, x: float, bottom: float, flip: bool, height: float, member=None) -> Layer:
        return Layer(pose, library.image(pose), x, bottom, flip, height, member.pose if member else pose.pose, member.expression if member else "calm")

    if hanuman is not None and scene.template == "journey":
        setup.mode = "fly"
        setup.carrying = state.carrying
        pose = library.pose("hanuman", "fly_mountain" if state.carrying else "fly", hanuman.expression)
        setup.layers.append(layer(pose, 0.5 * W, GROUND, False, HEIGHT[pose.pose] * H, hanuman))
        return setup
    if hanuman is not None and hanuman.pose == "raise_sword" and scene.template == "battle":
        setup.mode = "lift"
        state.carrying = setup.carrying = True
        crouch, aloft = library.pose("hanuman", "crouch_lift"), library.pose("hanuman", "raise_mountain")
        setup.layers.append(layer(crouch, 0.5 * W, GROUND, False, HEIGHT["crouch_lift"] * H, hanuman))
        setup.layers.append(layer(aloft, 0.5 * W, GROUND, False, HEIGHT["raise_mountain"] * H, hanuman))
        return setup
    if hanuman is not None and state.carrying and scene.template in {"legacy", "journey"}:
        setup.mode = "fly"
        setup.carrying = True
        pose = library.pose("hanuman", "fly_mountain")
        setup.layers.append(layer(pose, 0.5 * W, GROUND, False, HEIGHT["fly_mountain"] * H, hanuman))
        return setup
    setup.carrying = state.carrying
    stacked = 0
    for member in members:
        pose = library.pose(member.character_id, member.pose, member.expression)
        if pose is None:
            continue
        side = member.position
        flip = (side == "left" and pose.faces == "left") or (side == "right" and pose.faces == "right")
        if setup.lying:                    # stacked above the caption band: the first figure higher, the second below it
            height, x, bottom = 0.20 * H, 0.5 * W, (0.60 + stacked * 0.14) * H
            stacked += 1
        else:
            height, x, bottom = HEIGHT.get(pose.pose, 0.56) * H * (0.82 if len(members) > 1 else 1.0), X.get(side, 0.5) * W, GROUND
        setup.layers.append(layer(pose, x, bottom, flip, height, member))
    return setup


_SCALED: dict[tuple, Image.Image] = {}


def scaled(layer: Layer) -> Image.Image:
    key = (str(layer.pose.path), round(layer.height))
    if key not in _SCALED:
        _SCALED[key] = _fitted(layer.image, layer.height, 0.86 * W if layer.pose.pose in {"lie", "fly", "fly_mountain"} else 0.55 * W)
    return _SCALED[key]


def _beat_levels(setup: SceneSetup, t: float) -> tuple[float, float, float, str | None]:
    """flash, dissolve and petals strengths now, and the place label to show."""
    flash = dissolve = petals = 0.0
    label = None
    for at, action, text in setup.beats:
        if action in {"flash", "raise_sword", "rear", "cannon_fire"}:
            flash = max(flash, clamp(1 - abs(t - at) / 0.22))
        elif action == "dissolve":
            dissolve = max(dissolve, ease(clamp((t - at) / 1.2)))
        elif action == "petals" and t >= at:
            petals = max(petals, ease(clamp((t - at) / 0.8)))
        elif action == "place_label" and text and at - 0.1 <= t <= at + 3.0:
            label = text
    return flash, dissolve, petals, label


def render_scene(setup: SceneSetup, t: float) -> Image.Image:
    """The RGBA frame at ``t`` seconds into the scene (before captions)."""
    d = max(setup.duration, 0.1)
    u = t / d
    mode, template = setup.mode, setup.template
    pan, zoom, tilt = 0.5, 1.0, 0.55
    if mode == "fly":
        pan, zoom, tilt = 0.1 + 0.8 * ease(u), 1.05 + 0.1 * u, 0.35
    elif template == "hero_entry":
        pan, zoom = 0.15 + 0.5 * u, 1.0 + 0.10 * ease(u)
    elif template == "vigil":
        pan, zoom = 0.25 + 0.30 * u, 1.0 + 0.10 * ease(u)
    elif template == "court":
        pan, zoom = 0.75 - 0.4 * u, 1.10 - 0.07 * ease(u)
    elif template == "legacy":
        pan, zoom = 0.4 + 0.2 * u, 1.12 - 0.10 * ease(u)
    else:
        pan, zoom = 0.3 + 0.35 * u, 1.0 + 0.07 * ease(u)
    canvas = camera(setup.background, zoom, pan, tilt)
    flash, dissolve, petals, label = _beat_levels(setup, t)
    if dissolve:
        canvas = Image.blend(canvas, Image.new("RGBA", (W, H), (40, 50, 55, 255)), 0.30 * dissolve)
    if mode == "fly":
        fog(canvas, t, 0.65, 260, 0.62)
        fog(canvas, t + 3, 0.5, 420, 0.84)
        layer = setup.layers[0]
        image = scaled(layer)
        cx = 120 + 480 * ease(u * 0.9 + 0.05)
        cy = 640 + 40 * math.sin(t * 2.2) - 80 * u
        for i in range(7):
            yy = cy - 160 + i * 55
            xx = cx - 380 - ((t * 900 + i * 173) % 500)
            ImageDraw.Draw(canvas).line((xx, yy, xx + 150, yy), fill=(255, 255, 255, 70), width=3)
        place(canvas, image, cx, cy + image.height / 2, flip=layer.pose.faces == "left", rotation=-4 + 3 * math.sin(t * 2.2))
    elif mode == "lift":
        _lift(canvas, setup, t)
    else:
        for layer in setup.layers:
            image = scaled(layer)
            lying_bob = 1.0 if setup.lying else breathe(t)
            if not setup.lying:
                shadow(canvas, layer.x, image.width * 0.7, layer.bottom)
            place(canvas, image, layer.x, layer.bottom + 4, sy=lying_bob, flip=layer.flip, rotation=0.0 if setup.lying else 0.5 * math.sin(t * 0.9 + layer.x))
        if template in {"vigil", "confrontation", "journey"}:
            fog(canvas, t, 0.45 if template == "vigil" else 0.3, 22)
    color, amount = GRADE.get(setup.time_of_day, GRADE["night"])
    tint(canvas, color, amount)
    if "torch" in setup.props:
        glow = 0.5 + 0.5 * math.sin(t * 9) * math.sin(t * 3.7)
        blob(canvas, 90, 520, 200, 150, (255, 170, 60), 0.10 + 0.07 * glow)
        blob(canvas, W - 90, 520, 200, 150, (255, 170, 60), 0.08 + 0.06 * (1 - glow))
    if "diya" in setup.props:
        for cx in (0.2 * W, 0.8 * W):
            blob(canvas, cx, GROUND + 20, 90, 60, (255, 190, 90), 0.22 + 0.06 * math.sin(t * 6 + cx))
    if petals:
        sparkles(canvas, t, W / 2, 900, 330, 34, (255, 170, 190), petals, 800, seed=11)
        blob(canvas, W / 2, 420, 330, 200, (190, 255, 130), 0.14 * petals)
    if flash:
        blob(canvas, W / 2, 620, 520, 640, (255, 232, 160), 0.9 * flash)
        tint(canvas, (255, 236, 180), 0.55 * flash)
    if label:
        _label(canvas, label, t)
    return canvas


def _lift(canvas: Image.Image, setup: SceneSetup, t: float) -> None:
    crouch, aloft = setup.layers
    swap = 2.35
    strain = 1 - ease(clamp((t - 0.2) / 2.1))
    flash = max(0.0, 1 - abs(t - swap) / 0.22)
    shadow(canvas, W / 2, 430 if t < swap else 370)
    if t < swap:
        image = scaled(crouch)
        place(canvas, image, W / 2 - 10 + math.sin(t * 38) * 3.2 * strain, GROUND + 4, rotation=0.6 * math.sin(t * 17) * strain, sy=breathe(t, 0.9, 0.008))
    else:
        k = ease(clamp((t - swap) / 0.55))
        image = scaled(aloft)
        place(canvas, image, W / 2 - 30, GROUND - 7 * math.sin(t * 4.4) * k + 55 * (1 - k), sy=breathe(t, 0.9, 0.008))
    blob(canvas, W / 2 - 10, 300 if t < swap else 240, 250, 110, (190, 255, 120), 0.25 + 0.15 * math.sin(t * 5) + 0.5 * flash)
    sparkles(canvas, t, W / 2, GROUND, 230, 14, (230, 210, 160), 0.5 * (strain + 0.3), 90, seed=7)
    if flash:
        blob(canvas, W / 2, 620, 520, 640, (255, 232, 160), 0.9 * flash)
        tint(canvas, (255, 236, 180), 0.55 * flash)


def _label(canvas: Image.Image, text: str, t: float) -> None:
    from tubeforge.media.watermark import load_font

    font = load_font("inter", 700, 30, text)
    draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    box = draw.textbbox((0, 0), text, font=font)
    width, height = box[2] - box[0] + 44, box[3] - box[1] + 26
    pill = Image.new("RGBA", (width, height), (14, 12, 26, 190))
    ImageDraw.Draw(pill).text((22, 10 - box[1]), text, font=font, fill=(255, 224, 140, 255))
    canvas.alpha_composite(pill, ((W - width) // 2, 150))
