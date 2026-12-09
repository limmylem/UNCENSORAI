"""Draws the app icon (mac/AppIcon.icns). Run once: python3 mac/make_icon.py"""
from pathlib import Path
from PIL import Image, ImageDraw

S = 1024
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
grad = Image.new("RGBA", (S, S))
gd = ImageDraw.Draw(grad)
for y in range(S):
    t = y / S
    gd.line([(0, y), (S, y)], fill=(int(40 + 40 * t), int(70 + 20 * t), int(200 - 60 * t), 255))
mask = Image.new("L", (S, S), 0)
ImageDraw.Draw(mask).rounded_rectangle([90, 90, S - 90, S - 90], radius=190, fill=255)
img.paste(grad, (0, 0), mask)
d = ImageDraw.Draw(img)
# chat bubble
d.rounded_rectangle([250, 280, 774, 660], radius=110, fill=(245, 247, 255, 255))
d.polygon([(340, 640), (330, 770), (470, 655)], fill=(245, 247, 255, 255))
# three dots
for x in (380, 512, 644):
    d.ellipse([x - 42, 428, x + 42, 512], fill=(60, 90, 200, 255))
out = Path(__file__).with_name("AppIcon.icns")
img.save(out, sizes=[(16, 16), (32, 32), (64, 64), (128, 128), (256, 256), (512, 512), (1024, 1024)])
img.resize((256, 256)).save(Path(__file__).with_name("icon-preview.png"))
print("wrote", out)
