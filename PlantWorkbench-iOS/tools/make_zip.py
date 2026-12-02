# 把 ios-pack 打成一个 zip，方便拷到 Mac 或推到 GitHub
import os
import sys
import zipfile

SOURCE = r"D:\log\ios-pack"
TARGET = r"D:\log\PlantWorkbench-iOS.zip"

SKIP_DIRS = {"__pycache__", ".git", "build", "DerivedData"}
SKIP_FILES = {".DS_Store"}

if os.path.exists(TARGET):
    os.remove(TARGET)

count = 0
total = 0
with zipfile.ZipFile(TARGET, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
    for root, dirs, files in os.walk(SOURCE):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            if name in SKIP_FILES:
                continue
            absolute = os.path.join(root, name)
            relative = os.path.relpath(absolute, SOURCE).replace("\\", "/")
            archive.write(absolute, relative)
            count += 1
            total += os.path.getsize(absolute)

print("打包完成: %s" % TARGET)
print("文件数: %d，原始大小: %.1f KB，压缩包: %.1f KB" % (
    count, total / 1024.0, os.path.getsize(TARGET) / 1024.0))

print("\n包内结构（前 30 项）:")
with zipfile.ZipFile(TARGET) as archive:
    names = archive.namelist()
for name in names[:30]:
    print("  ", name)
if len(names) > 30:
    print("   ... 共 %d 项" % len(names))

required = [
    "PlantWorkbench.xcodeproj/project.pbxproj",
    "PlantWorkbench.xcodeproj/xcshareddata/xcschemes/PlantWorkbench.xcscheme",
    "PlantWorkbench/Info.plist",
    "PlantWorkbench/AppDelegate.swift",
    "PlantWorkbench/Palette.swift",
    "PlantWorkbench/PlantWorkbenchViewController.swift",
    "PlantWorkbench/native-shim-ios.js",
    "PlantWorkbench/www/index.html",
    "PlantWorkbench/Assets.xcassets/AppIcon.appiconset/Contents.json",
    ".github/workflows/build-ipa.yml",
    "project.yml",
    "README.md",
]
missing = [item for item in required if item not in names]
if missing:
    print("\n!! 缺少文件:", missing)
    sys.exit(1)
print("\n关键文件齐全")
