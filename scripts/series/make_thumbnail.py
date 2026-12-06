"""Render a shaped Devanagari title over an episode still."""
from __future__ import annotations

import argparse
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps, features
from scripts.series.episode_spec import load_episode

FONTS = [Path('/usr/share/fonts/truetype/noto/NotoSerifDevanagari-Bold.ttf'), Path('/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf')]


def render_thumbnail(source: Path, headline: str, number: int, size: tuple[int, int]) -> Image.Image:
    fontpath = next((p for p in FONTS if p.is_file()), None)
    if fontpath is None:
        raise RuntimeError('Noto Devanagari bold font is required')
    if not features.check_feature('raqm'):
        raise RuntimeError('Pillow libraqm is required for correct Devanagari shaping')
    image = ImageOps.fit(Image.open(source).convert('RGB'), size, method=Image.Resampling.LANCZOS).convert('RGBA')
    w, h = size
    portrait = h > w
    overlay = Image.new('RGBA', size)
    pixels = ImageDraw.Draw(overlay)
    start = .45 if portrait else .35
    for y in range(h):
        alpha = round(235 * max(0, (y / h - start) / (1 - start)) ** .8)
        pixels.line((0, y, w, y), fill=(0, 0, 0, alpha))
    image = Image.alpha_composite(image, overlay)
    draw = ImageDraw.Draw(image)
    # Headline: large, gold-white with a heavy outline, split over at most two lines to stay big.
    words = headline.split()
    lines = [headline]
    if len(words) > 1 and (portrait or len(headline) > 14):
        half = max(1, len(words) // 2)
        lines = [' '.join(words[:half]), ' '.join(words[half:])]
    size_px = int(w * (.17 if portrait else .11))
    def fit(px):
        return ImageFont.truetype(str(fontpath), px, layout_engine=ImageFont.Layout.RAQM)
    font = fit(size_px)
    while max(draw.textbbox((0, 0), ln, font=font, stroke_width=6)[2] for ln in lines) > w * .88 and size_px > 24:
        size_px -= 4
        font = fit(size_px)
    line_h = int(size_px * 1.28)
    top = int(h * (.70 if portrait else .62))
    for k, ln in enumerate(lines):
        draw.text((w * .5, top + k * line_h), ln, anchor='ma', font=font, fill=(255, 226, 120), stroke_width=max(4, w // 150), stroke_fill=(20, 8, 0))
    # Episode badge (gold roundel) and a series strap.
    radius = int(w * (.075 if portrait else .045))
    cx, cy = int(w * .12), int(h * .075)
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=(214, 160, 40), outline=(255, 236, 170), width=max(2, w // 300))
    badge = fit(int(radius * 1.15))
    draw.text((cx, cy), f'{number}', anchor='mm', font=badge, fill=(40, 12, 0))
    strap = fit(int(w * (.05 if portrait else .03)))
    draw.text((w * .5, h * .035), 'महाभारत कथा', anchor='ma', font=strap, fill=(255, 236, 190), stroke_width=max(2, w // 400), stroke_fill=(20, 8, 0))
    return image.convert('RGB')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('episode')
    args = parser.parse_args()
    ep = load_episode(args.episode)
    thumb = ep.data['thumbnail']
    folder = ep.directory / 'stills'
    candidates = [folder / (thumb['still_id'] + suffix) for suffix in ('.png', '.jpg', '.jpeg', '.webp')]
    source = next((p for p in candidates if p.is_file()), None)
    if source is None:
        raise SystemExit('Thumbnail still is missing')
    for size in ((1280, 720), (1080, 1920)):
        render_thumbnail(source, thumb['headline_devanagari'], ep.data['episode'], size).save(ep.directory / f'thumb_{size[0]}x{size[1]}.jpg', quality=92)
    print('Pillow RAQM shaping used; visual inspection of conjuncts remains required.')

if __name__ == '__main__':
    main()
