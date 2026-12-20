#!/usr/bin/env python3
"""Generate the Trade Game application icon (candlestick + trend line motif).

Outputs:
  build/icon.svg   - vector source for designers
  build/icon.png   - 512px master
  build/icon.ico   - Windows multi-size icon (16..256)
  public/icon.png  - favicon / web icon

Run:  uv run --with pillow --directory backend python scripts/make_icon.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
PUBLIC = ROOT / "public"


def lerp(a: int, b: int, t: float) -> int:
    return int(round(a + (b - a) * t))


def rounded_gradient(size: int, radius: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    top = (18, 38, 64)
    bottom = (7, 15, 27)
    gradient = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    pixels = gradient.load()
    for y in range(size):
        t = y / max(size - 1, 1)
        color = (lerp(top[0], bottom[0], t), lerp(top[1], bottom[1], t), lerp(top[2], bottom[2], t), 255)
        for x in range(size):
            pixels[x, y] = color
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    img.paste(gradient, (0, 0), mask)

    # Subtle cyan glow in the upper-right, clipped by the rounded tile.
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    gdraw.ellipse(
        [size * 0.45, -size * 0.28, size * 1.25, size * 0.55],
        fill=(56, 189, 248, 58),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.11))
    clipped = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    clipped.paste(glow, (0, 0), mask)
    img = Image.alpha_composite(img, clipped)

    # Inner border.
    border = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bdraw = ImageDraw.Draw(border)
    bdraw.rounded_rectangle(
        [size * 0.012, size * 0.012, size * 0.988, size * 0.988],
        radius=radius * 0.985,
        outline=(125, 211, 252, 92),
        width=max(int(size * 0.012), 1),
    )
    return Image.alpha_composite(img, border)


def draw_icon(base: int = 2048) -> Image.Image:
    s = base / 1024.0  # design coordinates are on a 1024 grid

    def pt(x: float, y: float) -> tuple[int, int]:
        return (int(round(x * s)), int(round(y * s)))

    img = rounded_gradient(base, radius=int(210 * s))
    draw = ImageDraw.Draw(img)

    # Faint chart grid lines.
    for y in (360, 540, 720):
        draw.line(
            [pt(110, y), pt(914, y)],
            fill=(148, 163, 184, 23),
            width=max(int(3 * s), 1),
        )

    candles = [
        # (cx, wick_top, wick_bottom, body_top, body_bottom, color)
        (262, 486, 830, 586, 766, (245, 72, 74, 255)),      # red up
        (512, 356, 690, 430, 628, (22, 199, 132, 255)),     # green down
        (762, 162, 548, 246, 492, (245, 72, 74, 255)),      # red up
    ]
    body_w = 138
    wick_w = 30
    for cx, wtop, wbottom, btop, bbottom, color in candles:
        # soft drop shadow
        shadow = Image.new("RGBA", (base, base), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(shadow)
        sdraw.rounded_rectangle(
            [pt(cx - body_w / 2, btop + 14), pt(cx + body_w / 2, bbottom + 18)],
            radius=int(22 * s),
            fill=(0, 0, 0, 110),
        )
        shadow = shadow.filter(ImageFilter.GaussianBlur(16 * s))
        img = Image.alpha_composite(img, shadow)
        draw = ImageDraw.Draw(img)

        draw.rounded_rectangle(
            [pt(cx - wick_w / 2, wtop), pt(cx + wick_w / 2, wbottom)],
            radius=int(wick_w / 2 * s),
            fill=color,
        )
        draw.rounded_rectangle(
            [pt(cx - body_w / 2, btop), pt(cx + body_w / 2, bbottom)],
            radius=int(24 * s),
            fill=color,
        )
        # subtle highlight on the body
        draw.rounded_rectangle(
            [pt(cx - body_w / 2 + 14, btop + 14), pt(cx - body_w / 2 + 34, bbottom - 14)],
            radius=int(10 * s),
            fill=(255, 255, 255, 38),
        )

    # Golden trend line with nodes, drawn on top so the "curve" reads clearly.
    line_points = [
        (152, 782),
        (330, 706),
        (472, 592),
        (606, 516),
        (742, 356),
        (864, 226),
    ]
    scaled_points = [pt(x, y) for x, y in line_points]

    glow_layer = Image.new("RGBA", (base, base), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow_layer)
    gdraw.line(scaled_points, fill=(251, 191, 36, 130), width=int(54 * s), joint="curve")
    glow_layer = glow_layer.filter(ImageFilter.GaussianBlur(18 * s))
    img = Image.alpha_composite(img, glow_layer)
    draw = ImageDraw.Draw(img)

    draw.line(scaled_points, fill=(251, 191, 36, 255), width=int(30 * s), joint="curve")
    for x, y in scaled_points:
        r = 17
        if (x, y) == line_points[-1]:
            r = 26
        draw.ellipse([pt(x - r, y - r), pt(x + r, y + r)], fill=(11, 20, 34, 255), outline=(253, 224, 71, 255), width=int(9 * s))

    # Final arrow head at the top-right end.
    ax, ay = 880, 196
    draw.polygon(
        [pt(ax + 18, ay - 20), pt(ax - 44, ay - 10), pt(ax - 6, ay + 48)],
        fill=(251, 191, 36, 255),
    )
    return img


def main() -> None:
    BUILD.mkdir(parents=True, exist_ok=True)
    PUBLIC.mkdir(parents=True, exist_ok=True)
    master = draw_icon(2048).resize((512, 512), Image.Resampling.LANCZOS)
    master.save(BUILD / "icon.png")
    master.resize((256, 256), Image.Resampling.LANCZOS).save(PUBLIC / "icon.png")
    master.save(
        BUILD / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    # Also keep a 1024px master for future packaging needs.
    draw_icon(2048).resize((1024, 1024), Image.Resampling.LANCZOS).save(BUILD / "icon-1024.png")
    print("Generated build/icon.png, build/icon.ico, public/icon.png")


if __name__ == "__main__":
    main()
