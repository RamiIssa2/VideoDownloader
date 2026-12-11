"""Draws the default app icon (a download arrow) into app/ui/assets/app.ico.

Developer helper, not part of the app. Needs Pillow (pip install pillow).
You do not need to run it: the .ico is already in the project. To use your own
logo, just replace app/ui/assets/app.ico with your .ico file (256x256 inside).
"""

from pathlib import Path

from PIL import Image, ImageDraw

BLUE = (37, 99, 235, 255)        # the app's accent colour (light theme)
WHITE = (255, 255, 255, 255)
SIZE = 1024                      # drawn big, then shrunk smooth


def draw() -> Image.Image:
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((32, 32, SIZE - 32, SIZE - 32), radius=220, fill=BLUE)
    cx = SIZE // 2
    # arrow: shaft, head
    d.rectangle((cx - 70, 190, cx + 70, 520), fill=WHITE)
    d.polygon([(cx - 230, 480), (cx + 230, 480), (cx, 760)], fill=WHITE)
    # tray under the arrow
    d.rounded_rectangle((220, 790, SIZE - 220, 860), radius=35, fill=WHITE)
    return img


def main() -> None:
    target = Path(__file__).resolve().parents[1] / "app" / "ui" / "assets" / "app.ico"
    big = draw()
    big.resize((256, 256), Image.LANCZOS).save(
        target, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64),
                       (128, 128), (256, 256)])
    print("wrote", target)


if __name__ == "__main__":
    main()
