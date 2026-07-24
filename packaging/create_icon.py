from pathlib import Path

from PIL import Image, ImageDraw


target = Path(__file__).with_name("app.ico")
image = Image.new("RGBA", (256, 256), "#172840")
draw = ImageDraw.Draw(image)
draw.line([(57, 207), (87, 146), (132, 91), (197, 44)], fill="white", width=16, joint="curve")
draw.polygon([(83, 151), (76, 82), (122, 119), (121, 64), (169, 83), (202, 40), (185, 122), (137, 166)], fill="white")
image.save(target, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print(target)
