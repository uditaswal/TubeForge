"""Original CPU-only animation study. Supply one WAV for each narration paragraph."""

import argparse
import math
import random
import subprocess
import time
from pathlib import Path

import numpy as np
import soundfile as sf
from PIL import Image, ImageDraw, ImageFont

from tubeforge.media import finish, mastering
from tubeforge.providers.voice.google_tts import decode_wav

SIZE = (1280, 720)
FPS = 30
RATE = 48000
PAPER = "#e7d6ad"
INK = "#1d302c"
GOLD = "#ffcb74"
SEA = "#163b41"
GREEN = "#597761"
RED = "#a74a32"
ROUTE = [(439, 238), (493, 282), (559, 270), (613, 318), (682, 328), (726, 396), (779, 425), (859, 484)]
LAND = [(86, 160), (162, 142), (234, 157), (301, 129), (353, 151), (397, 195), (444, 202),
        (492, 239), (542, 206), (606, 211), (644, 256), (697, 244), (764, 274), (801, 308),
        (868, 295), (945, 326), (992, 371), (1058, 359), (1140, 395), (1195, 447),
        (1159, 508), (1082, 511), (1029, 481), (952, 491), (892, 522), (829, 504),
        (806, 459), (745, 452), (699, 480), (626, 480), (666, 413), (587, 384), (534, 394),
        (469, 344), (412, 333), (367, 291), (285, 285), (235, 252), (181, 264), (119, 240)]
FONTS = {
    "title": ImageFont.truetype("DejaVuSerif.ttf", 58),
    "label": ImageFont.truetype("DejaVuSans-Bold.ttf", 18),
    "small": ImageFont.truetype("DejaVuSansMono.ttf", 15),
    "number": ImageFont.truetype("DejaVuSerif.ttf", 80),
}


def label(draw, position, text, *, color=PAPER, font="label", anchor="lt"):
    draw.text(position, text, font=FONTS[font], fill=color, anchor=anchor)


def backdrop(color, grain):
    base = Image.new("RGB", SIZE, color)
    pixels = np.asarray(base, dtype=np.int16)
    return Image.fromarray(np.uint8(np.clip(pixels + grain, 0, 255)))


def ease(value):
    t = min(1.0, max(0.0, value))
    return t * t * (3 - 2 * t)


def ship(draw, x, y, scale=1):
    def profile(points):
        return [(x + px * scale, y + py * scale) for px, py in points]

    draw.polygon(profile([(-94, -12), (112, -12), (90, 13), (-76, 13)]), fill=INK)
    draw.polygon(profile([(-82, 3), (100, 3), (90, 13), (-76, 13)]), fill=RED)
    draw.polygon(profile([(-82, -12), (-82, -38), (-48, -38), (-48, -12)]), fill=PAPER)
    draw.line(profile([(-69, -38), (-69, -51)]), fill=INK, width=2)
    for i, color in enumerate(("#b95b3f", "#d99e59", "#62857a", "#b95b3f", "#d99e59")):
        left = -38 + i * 24
        draw.polygon(profile([(left, -13), (left, -30), (left + 21, -30), (left + 21, -13)]), fill=color)


def map_base(grain):
    base = backdrop(SEA, grain)
    draw = ImageDraw.Draw(base)
    for x in range(60, 1240, 52):
        draw.line((x, 161, x, 617), fill="#294a4c")
    for y in range(170, 620, 52):
        draw.line((58, y, 1220, y), fill="#294a4c")
    draw.polygon([(x + 7, y + 9) for x, y in LAND], fill="#0e292f")
    draw.polygon(LAND, fill=GREEN, outline="#b9b78e", width=2)
    # Stipple follows the land mask so ocean and coast remain readable.
    mask = Image.new("1", SIZE)
    ImageDraw.Draw(mask).polygon(LAND, fill=1)
    rng = random.Random(89)
    for _ in range(6500):
        x, y = rng.randrange(90, 1195), rng.randrange(160, 525)
        if mask.getpixel((x, y)):
            draw.line((x, y, x + 2, y - 1), fill=rng.choice(("#71836b", "#485e50", "#859275")))
    draw.polygon([(520, 281), (546, 257), (585, 263), (607, 287), (640, 285),
                  (628, 332), (598, 342), (577, 310), (547, 320)], fill="#2b5f62")
    return base


def atlas(base, progress):
    frame = base.copy()
    draw = ImageDraw.Draw(frame)
    label(draw, (64, 42), "GEOGRAPHY  /  PANAMA", color=GOLD, font="small")
    label(draw, (60, 75), "A ship goes uphill", font="title")
    label(draw, (420, 199), "ATLANTIC", font="small")
    label(draw, (590, 354), "GATUN LAKE", font="small")
    label(draw, (854, 548), "PACIFIC", font="small")
    draw.line(ROUTE, fill="#213936", width=12, joint="curve")
    draw.line(ROUTE, fill="#91a28a", width=2, joint="curve")
    position = ease(progress * 1.35) * 4
    index = min(int(position), len(ROUTE) - 2)
    x, y = (a + (b - a) * (position - index) for a, b in zip(ROUTE[index], ROUTE[index + 1]))
    draw.line([*ROUTE[:index + 1], (x, y)], fill=GOLD, width=6, joint="curve")
    draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=GOLD, outline=INK, width=3)
    label(draw, (75, 486), "+26 m", color=GOLD, font="number")
    label(draw, (81, 584), "Sea level to Gatun Lake")
    draw.line((64, 643, 1216, 643), fill="#7c9385")
    label(draw, (64, 664), "SCHEMATIC ROUTE  /  NOT TO SCALE", font="small")
    return frame


def bridge_base(grain):
    base = backdrop("#253c3e", grain)
    draw = ImageDraw.Draw(base)
    draw.polygon([(422, 148), (1216, 96), (1216, 516), (390, 484)], fill="#9dbcb0", outline=INK, width=12)
    draw.polygon([(414, 315), (522, 259), (667, 290), (778, 252), (921, 296),
                  (1036, 271), (1210, 300), (1210, 499), (407, 473)], fill=GREEN)
    draw.polygon([(408, 470), (1210, 501), (1210, 334), (949, 318), (876, 362),
                  (734, 364), (600, 410)], fill="#578a85")
    draw.line((844, 122, 818, 494), fill=INK, width=15)
    draw.polygon([(0, 588), (410, 506), (1225, 548), (1280, 603), (1280, 720), (0, 720)], fill=INK)
    draw.line((430, 536, 1214, 573), fill="#62857a", width=3)
    return base


def bridge(base, progress):
    frame = base.copy()
    draw = ImageDraw.Draw(frame)
    # A single cutout pose, with independent head and arm timing.
    bob = round(math.sin(progress * math.pi) * 8)
    draw.polygon([(182, 588), (199, 433), (222, 364), (310, 353), (370, 395),
                  (421, 552), (373, 628), (194, 632)], fill="#355553", outline=INK, width=7)
    draw.polygon([(236, 374), (251, 402), (322, 402), (339, 368)], fill="#c28951", outline=INK, width=5)
    head = [(227, 349), (210, 308), (213, 258), (251, 224), (315, 220),
            (350, 251), (351, 285), (374, 301), (353, 308), (346, 338), (313, 362), (270, 362)]
    draw.polygon([(x, y + bob) for x, y in head], fill="#cf9d70", outline=INK, width=6)
    draw.polygon([(206, 272 + bob), (194, 235 + bob), (214, 208 + bob), (279, 189 + bob),
                  (340, 207 + bob), (355, 244 + bob), (388, 257 + bob), (312, 262 + bob)],
                 fill="#31494a", outline=INK, width=6)
    draw.line((223, 244 + bob, 307, 240 + bob), fill=GOLD, width=4)
    draw.line((326, 281 + bob, 344, 278 + bob), fill=INK, width=4)
    draw.line((326, 325 + bob, 344, 322 + bob), fill=INK, width=3)
    hand_x = 511 + 113 * ease(progress)
    draw.line([(332, 414), (408, 507), (hand_x, 444)], fill=INK, width=49, joint="curve")
    draw.line([(332, 414), (408, 507), (hand_x, 444)], fill="#355553", width=38, joint="curve")
    draw.ellipse((hand_x - 14, 430, hand_x + 16, 457), fill="#cf9d70", outline=INK, width=3)
    draw.line((hand_x, 434, hand_x + 30, 420), fill="#cf9d70", width=7)
    label(draw, (64, 46), "ON BOARD  /  PANAMA", color=GOLD, font="small")
    label(draw, (71, 658), "AHEAD: THE FIRST LOCK", color=PAPER, font="small")
    return frame


def cutaway(base, progress, crossing=False):
    frame = base.copy()
    draw = ImageDraw.Draw(frame)
    label(draw, (64, 42), "ENGINEERING  /  PANAMA", color=RED, font="small")
    label(draw, (60, 75), "Across the divide" if crossing else "Inside a lock", color=INK, font="title")
    draw.line((64, 155, 1216, 155), fill=INK)
    if crossing:
        steps = [(65, 478), (247, 478), (247, 432), (344, 432), (344, 376), (444, 376),
                 (444, 320), (839, 320), (839, 373), (934, 373), (934, 431), (1033, 431),
                 (1033, 478), (1215, 478)]
        draw.polygon([*steps, (1215, 605), (65, 605)], fill="#bda579")
        draw.line(steps, fill=SEA, width=8)
        t = ease(progress * 1.10)
        # Travel along the outline so the ship rises in place at each lock.
        track = [(122, 478), *steps[1:-1], (1157, 478)]
        lengths = [math.dist(a, b) for a, b in zip(track, track[1:])]
        distance = t * sum(lengths)
        for (start, end), length in zip(zip(track, track[1:]), lengths):
            if distance <= length or end == track[-1]:
                x, y = (a + (b - a) * distance / length for a, b in zip(start, end))
                break
            distance -= length
        ship(draw, x, y - 2, 0.58)
        for name, x_label, y_label in [("ATLANTIC", 83, 520), ("GATUN LAKE", 540, 272), ("PACIFIC", 1080, 520)]:
            label(draw, (x_label, y_label), name, color=INK, font="small")
        status = "UP THROUGH THE LOCKS" if x < 444 else "ACROSS GATUN LAKE" if x < 839 else "DOWN TO SEA LEVEL"
    else:
        level = ease((progress - 0.33) / 0.46)
        water_y = round(451 - level * 140)
        ship_x = 120 + 528 * ease(progress / 0.23) + 332 * ease((progress - 0.83) / 0.17)
        draw.polygon([(62, 471), (396, 471), (396, 520), (890, 520), (890, 350),
                      (1218, 350), (1218, 608), (62, 608)], fill="#bda579")
        draw.rectangle((62, 451, 396, 471), fill="#578a85")
        draw.rectangle((396, water_y, 890, 520), fill="#578a85")
        draw.rectangle((890, 311, 1218, 350), fill="#578a85")
        draw.line((397, water_y, 886, water_y), fill="#b5e2d3", width=4)
        draw.line((1042, 349, 1042, 565, 521, 565, 521, 518), fill=INK, width=15)
        if 0.32 < progress < 0.81:
            for phase in (0, 0.25, 0.5, 0.75):
                x = 1030 - 486 * ((progress * 5 + phase) % 1)
                draw.ellipse((x - 5, 560, x + 5, 570), fill=GOLD)
        if progress > 0.24:
            draw.rectangle((390, 370, 401, 519), fill=INK)
        if progress < 0.83:
            draw.rectangle((884, 261, 897, 520), fill=INK)
        ship(draw, ship_x, water_y - 1, 0.74)
        label(draw, (1015, 279), "UPPER WATER", color=INK, font="small")
        label(draw, (650, 581), "SUPPLY CULVERT", color=INK, font="small", anchor="mt")
        status = "ENTER CHAMBER" if progress < 0.25 else "FILL CHAMBER" if progress < 0.83 else "LEVELS MATCH"
    draw.line((64, 643, 1216, 643), fill=INK)
    label(draw, (64, 664), "SIDE ELEVATION  /  NOT TO SCALE", color=INK, font="small")
    label(draw, (1216, 664), status, color=RED, font="small", anchor="rt")
    return frame


def render_picture(path, frame_counts):
    rng = np.random.default_rng(47)
    grain = rng.normal(0, 2.8, (SIZE[1], SIZE[0], 1)).astype(np.int16)
    ocean = map_base(grain)
    paper = backdrop(PAPER, grain)
    wheelhouse = bridge_base(grain)
    command = [
        "ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{SIZE[0]}x{SIZE[1]}", "-r", str(FPS), "-i", "pipe:0",
        "-an", "-filter_threads", "1", "-c:v", "libx264", "-threads", "2",
        "-preset", "ultrafast", "-crf", "17", "-pix_fmt", "yuv420p", str(path),
    ]
    with subprocess.Popen(command, stdin=subprocess.PIPE) as encoder:
        for scene, count in enumerate(frame_counts):
            for frame_index in range(count):
                progress = frame_index / max(count - 1, 1)
                if scene == 0:
                    frame = atlas(ocean, progress / 0.68) if progress < 0.68 else bridge(wheelhouse, (progress - 0.68) / 0.32)
                else:
                    frame = cutaway(paper, progress, crossing=scene == 2)
                encoder.stdin.write(frame.tobytes())
        encoder.stdin.close()
        if encoder.wait():
            raise RuntimeError("FFmpeg picture encode failed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Directory containing voice-1.wav through voice-3.wav")
    output = parser.parse_args().output
    started = time.monotonic()
    parts = []
    counts = []
    for index in range(1, 4):
        wav, rate = decode_wav((output / f"voice-{index}.wav").read_bytes())
        wav = mastering.resample_soxr(wav, rate, RATE)
        count = math.ceil((len(wav) / RATE + 0.55) * FPS)
        parts.append(np.pad(wav, (0, count * (RATE // FPS) - len(wav))))
        counts.append(count)
    if sum(counts) > 60 * FPS:
        raise ValueError("Narration and holds exceed the 60-second sample limit")
    raw, master, picture, final = (output / name for name in ("voice-assembly.wav", "master.wav", "picture.mp4", "final.mp4"))
    sf.write(raw, np.concatenate(parts), RATE, subtype="PCM_16")
    mastering.master_two_pass(raw, master, rate=RATE)
    render_picture(picture, counts)
    finish.mux(picture, master, final)
    print(f"{sum(counts) / FPS:.2f}s, scenes {counts}, build {time.monotonic() - started:.1f}s")
    print(finish.encoded_loudness(final))


if __name__ == "__main__":
    main()
