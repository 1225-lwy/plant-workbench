# 从 ../icon-512.png 生成 iOS AppIcon（iPhone 全尺寸 + 1024 商店图标）
# iOS 图标不能带透明通道，这里统一压到米色底上。
import json
import os

from PIL import Image

SRC = r"D:\log\icon-512.png"
APPICON = r"D:\log\ios-pack\PlantWorkbench\Assets.xcassets\AppIcon.appiconset"

SPECS = [
    ("20x20", "2x", 40),
    ("20x20", "3x", 60),
    ("29x29", "2x", 58),
    ("29x29", "3x", 87),
    ("40x40", "2x", 80),
    ("40x40", "3x", 120),
    ("60x60", "2x", 120),
    ("60x60", "3x", 180),
    ("1024x1024", "1x", 1024),
]

source = Image.open(SRC).convert("RGBA")
background = Image.new("RGBA", source.size, (246, 241, 230, 255))
flattened = Image.alpha_composite(background, source).convert("RGB")

images = []
for size, scale, pixels in SPECS:
    name = "icon-%d.png" % pixels if size == "1024x1024" else "icon-%s@%s.png" % (size.split("x")[0], scale)
    icon = flattened.resize((pixels, pixels), Image.LANCZOS)
    icon.save(os.path.join(APPICON, name), "PNG", optimize=True)
    images.append({
        "filename": name,
        "idiom": "ios" if size == "1024x1024" else "iphone",
        "scale": scale,
        "size": size,
    })

contents = {"images": images, "info": {"author": "xcode", "version": 1}}
with open(os.path.join(APPICON, "Contents.json"), "w", encoding="utf-8") as handle:
    json.dump(contents, handle, indent=2, ensure_ascii=False)
    handle.write("\n")

asset_root = {"info": {"author": "xcode", "version": 1}}
with open(os.path.join(os.path.dirname(APPICON), "Contents.json"), "w", encoding="utf-8") as handle:
    json.dump(asset_root, handle, indent=2)
    handle.write("\n")

accent = {
    "colors": [{
        "color": {
            "color-space": "srgb",
            "components": {"alpha": "1.000", "blue": "0x49", "green": "0x6A", "red": "0x4F"},
        },
        "idiom": "universal",
    }],
    "info": {"author": "xcode", "version": 1},
}
with open(os.path.join(os.path.dirname(APPICON), "AccentColor.colorset", "Contents.json"), "w", encoding="utf-8") as handle:
    json.dump(accent, handle, indent=2)
    handle.write("\n")

print("generated", len(images), "icons into", APPICON)
for item in images:
    path = os.path.join(APPICON, item["filename"])
    print("  ", item["filename"], os.path.getsize(path), "bytes")
