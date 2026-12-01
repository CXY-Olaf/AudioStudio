"""Draw the app icon (black rounded square with white waveform bars) -> icon.ico."""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "icon.ico"
SIZE = 256


def draw(size):
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    painter = ImageDraw.Draw(image)
    margin = int(size * 0.06)
    radius = int(size * 0.22)
    painter.rounded_rectangle((margin, margin, size - margin, size - margin),
                              radius=radius, fill=(24, 24, 27, 255))
    bars = [0.28, 0.5, 1.0, 0.62, 0.38]
    bar_width = int(size * 0.055)
    gap = int(size * 0.055)
    total = len(bars) * bar_width + (len(bars) - 1) * gap
    x = (size - total) // 2
    max_height = size * 0.42
    for factor in bars:
        height = int(max_height * factor)
        y0 = (size - height) // 2
        painter.rounded_rectangle((x, y0, x + bar_width, y0 + height),
                                  radius=bar_width // 2, fill=(255, 255, 255, 255))
        x += bar_width + gap
    return image


if __name__ == "__main__":
    base = draw(SIZE)
    base.save(OUT, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("icon written:", OUT)
