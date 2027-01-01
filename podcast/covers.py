"""Draw a plain cover for each show that has none: python3 covers.py"""
import zlib
from PIL import Image, ImageDraw, ImageFont
import feed

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf"
COLORS = [("#12343b", "#f2c14e"), ("#5b2333", "#f7f4f3"), ("#1f2a44", "#8ecae6"), ("#2d4739", "#f4d6a0")]

for n, (show, info) in enumerate(feed.shows().items()):
    path = feed.MEDIA / show / "cover.png"
    if path.exists():
        continue
    back, front = COLORS[n % len(COLORS)]
    img = Image.new("RGB", (1400, 1400), back)
    d = ImageDraw.Draw(img)
    seed = zlib.crc32(show.encode())
    for i in range(41):  # a row of bars, like a sound level meter
        h = 40 + (seed * (i + 3) * 7919 >> 5) % 360 * (1 - abs(i - 20) / 24)
        d.rounded_rectangle((110 + i * 29, 980 - h / 2, 126 + i * 29, 980 + h / 2), 8, fill=front)
    size = 170
    words, lines = info["title"].split(), []
    while True:
        font, lines, line = ImageFont.truetype(FONT, size), [], ""
        for w in words:
            if line and d.textlength(f"{line} {w}", font) > 1180:
                lines.append(line)
                line = w
            else:
                line = f"{line} {w}".strip()
        lines.append(line)
        if len(lines) * size * 1.2 < 560 and max(d.textlength(x, font) for x in lines) <= 1180:
            break
        size -= 10
    for i, x in enumerate(lines):
        d.text((110, 150 + i * size * 1.2), x, font=font, fill=front)
    d.text((110, 1230), info["language"].upper(), font=ImageFont.truetype(FONT, 60), fill=front)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    print(path)
