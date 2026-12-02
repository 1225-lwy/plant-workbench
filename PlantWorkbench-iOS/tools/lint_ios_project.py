# 校验手工写的 iOS 工程：解析 project.pbxproj、检查 UUID 引用、文件路径、plist、图标清单、scheme。
# 在 Windows 上没法编译 Swift，但结构性问题（引用悬空、路径写错、资源漏挂）可以在这里全部查出来。
import json
import os
import plistlib
import sys
import xml.etree.ElementTree as ET

ROOT = r"D:\log\ios-pack" if len(sys.argv) < 2 else sys.argv[1]

errors = []
notes = []


def fail(message):
    errors.append(message)


# ---------- 1. OpenStep plist 解析（pbxproj 用的就是这个格式） ----------

class Parser:
    def __init__(self, text):
        self.text = text
        self.pos = 0
        self.length = len(text)

    def error(self, message):
        line = self.text.count("\n", 0, self.pos) + 1
        raise ValueError("line %d: %s" % (line, message))

    def skip(self):
        while self.pos < self.length:
            ch = self.text[self.pos]
            if ch in " \t\r\n":
                self.pos += 1
            elif self.text.startswith("/*", self.pos):
                end = self.text.find("*/", self.pos + 2)
                if end < 0:
                    self.error("unterminated block comment")
                self.pos = end + 2
            elif self.text.startswith("//", self.pos):
                end = self.text.find("\n", self.pos + 2)
                self.pos = self.length if end < 0 else end + 1
            else:
                return

    def parse_value(self):
        self.skip()
        if self.pos >= self.length:
            self.error("unexpected end of file")
        ch = self.text[self.pos]
        if ch == "{":
            return self.parse_dict()
        if ch == "(":
            return self.parse_array()
        if ch == '"':
            return self.parse_quoted()
        return self.parse_bare()

    def parse_dict(self):
        self.pos += 1
        result = {}
        while True:
            self.skip()
            if self.pos >= self.length:
                self.error("unterminated dict")
            if self.text[self.pos] == "}":
                self.pos += 1
                return result
            key = self.parse_value()
            self.skip()
            if self.pos >= self.length or self.text[self.pos] != "=":
                self.error("expected '=' after key %r" % (key,))
            self.pos += 1
            value = self.parse_value()
            self.skip()
            if self.pos >= self.length or self.text[self.pos] != ";":
                self.error("expected ';' after value for %r" % (key,))
            self.pos += 1
            result[key] = value

    def parse_array(self):
        self.pos += 1
        result = []
        while True:
            self.skip()
            if self.pos >= self.length:
                self.error("unterminated array")
            if self.text[self.pos] == ")":
                self.pos += 1
                return result
            result.append(self.parse_value())
            self.skip()
            if self.pos < self.length and self.text[self.pos] == ",":
                self.pos += 1

    def parse_quoted(self):
        self.pos += 1
        out = []
        while True:
            if self.pos >= self.length:
                self.error("unterminated string")
            ch = self.text[self.pos]
            if ch == "\\":
                nxt = self.text[self.pos + 1:self.pos + 2]
                out.append({"n": "\n", "t": "\t", '"': '"', "\\": "\\"}.get(nxt, nxt))
                self.pos += 2
                continue
            if ch == '"':
                self.pos += 1
                return "".join(out)
            out.append(ch)
            self.pos += 1

    def parse_bare(self):
        start = self.pos
        while self.pos < self.length and self.text[self.pos] not in " \t\r\n;=,(){}\"":
            if self.text.startswith("/*", self.pos) or self.text.startswith("//", self.pos):
                break
            self.pos += 1
        if start == self.pos:
            self.error("unexpected character %r" % self.text[self.pos])
        return self.text[start:self.pos]


def is_uuid(token):
    return isinstance(token, str) and len(token) == 24 and all(c in "0123456789ABCDEF" for c in token)


objects = {}

# ---------- 2. 校验 pbxproj ----------

pbxproj_path = os.path.join(ROOT, "PlantWorkbench.xcodeproj", "project.pbxproj")
with open(pbxproj_path, "r", encoding="utf-8") as handle:
    pbx_text = handle.read()

if not pbx_text.startswith("// !$*UTF8*$!"):
    fail("pbxproj 缺少 '// !$*UTF8*$!' 头")

try:
    parser = Parser(pbx_text)
    root = parser.parse_value()
    parser.skip()
    if parser.pos != parser.length:
        raise ValueError("trailing content at offset %d" % parser.pos)
except ValueError as exc:
    fail("pbxproj 解析失败: %s" % exc)
    root = {}
else:
    raw_objects = root.get("objects")
    if not isinstance(raw_objects, dict):
        fail("pbxproj 里没有 objects 字典")
        raw_objects = {}
    for object_id, value in raw_objects.items():
        if not is_uuid(object_id):
            fail("对象 id 不是 24 位十六进制: %r" % (object_id,))
            continue
        if not isinstance(value, dict):
            fail("对象 %s 不是字典" % object_id)
            continue
        if "isa" not in value:
            fail("对象 %s 缺少 isa" % object_id)
        objects[object_id] = value
    notes.append("pbxproj 解析通过，%d 个对象" % len(objects))

if root:
    if not is_uuid(root.get("rootObject", "")):
        fail("rootObject 不是合法 UUID")
    elif root["rootObject"] not in objects:
        fail("rootObject 指向不存在的对象")
    if root.get("objectVersion") not in ("56", 56):
        fail("objectVersion 期望 56，实际 %r" % (root.get("objectVersion"),))

    # 所有被引用的 UUID 都必须有定义
    referenced = set()

    def walk(value):
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif is_uuid(value):
            referenced.add(value)

    walk(root)

    dangling = sorted(referenced - set(objects))
    if dangling:
        fail("有 %d 个 UUID 被引用但没有定义: %s" % (len(dangling), ", ".join(dangling)))

    # 每个对象必须有 isa
    for object_id, obj in objects.items():
        if "isa" not in obj:
            fail("对象 %s 缺少 isa" % object_id)

    # 目标/产品/构建阶段关系
    targets = [obj for obj in objects.values() if obj.get("isa") == "PBXNativeTarget"]
    if len(targets) != 1:
        fail("期望 1 个 PBXNativeTarget，实际 %d" % len(targets))
    project = [obj for obj in objects.values() if obj.get("isa") == "PBXProject"]
    if len(project) != 1:
        fail("期望 1 个 PBXProject，实际 %d" % len(project))

    if targets:
        target = targets[0]
        phase_names = []
        for phase_id in target.get("buildPhases", []):
            phase = objects.get(phase_id)
            if phase is None:
                fail("构建阶段 %s 未定义" % phase_id)
                continue
            phase_names.append(phase.get("isa"))

        if "PBXSourcesBuildPhase" not in phase_names:
            fail("缺少 PBXSourcesBuildPhase")
        if "PBXResourcesBuildPhase" not in phase_names:
            fail("缺少 PBXResourcesBuildPhase")

        def file_ref_for(build_phase_isa):
            refs = []
            for phase_id in target.get("buildPhases", []):
                phase = objects.get(phase_id, {})
                if phase.get("isa") != build_phase_isa:
                    continue
                for build_file_id in phase.get("files", []):
                    build_file = objects.get(build_file_id)
                    if build_file is None:
                        fail("构建文件 %s 未定义" % build_file_id)
                        continue
                    file_ref = objects.get(build_file.get("fileRef", ""))
                    if file_ref is None:
                        fail("fileRef %s 未定义" % build_file.get("fileRef"))
                        continue
                    refs.append(file_ref.get("path"))
            return refs

        sources = file_ref_for("PBXSourcesBuildPhase")
        resources = file_ref_for("PBXResourcesBuildPhase")

        for expected in ("AppDelegate.swift", "Palette.swift", "PlantWorkbenchViewController.swift"):
            if expected not in sources:
                fail("Sources 阶段缺少 %s" % expected)
        for expected in ("www", "Assets.xcassets", "native-shim-ios.js"):
            if expected not in resources:
                fail("Resources 阶段缺少 %s" % expected)

        settings = {}
        config_list = objects.get(target.get("buildConfigurationList", ""), {})
        for config_id in config_list.get("buildConfigurations", []):
            config = objects.get(config_id, {})
            settings[config.get("name")] = config.get("buildSettings", {})
        for name in ("Debug", "Release"):
            build_settings = settings.get(name)
            if not build_settings:
                fail("缺少 %s 构建配置" % name)
                continue
            if build_settings.get("PRODUCT_BUNDLE_IDENTIFIER") != "com.dsh.plantworkbench":
                fail("%s 的包名不是 com.dsh.plantworkbench" % name)
            if build_settings.get("INFOPLIST_FILE") != "PlantWorkbench/Info.plist":
                fail("%s 的 INFOPLIST_FILE 指向错误" % name)
            if build_settings.get("GENERATE_INFOPLIST_FILE") != "NO":
                fail("%s 必须关掉 GENERATE_INFOPLIST_FILE（我们用自备的 Info.plist）" % name)
            if build_settings.get("SWIFT_VERSION") != "5.0":
                fail("%s 的 SWIFT_VERSION 应为 5.0" % name)
            if build_settings.get("ASSETCATALOG_COMPILER_APPICON_NAME") != "AppIcon":
                fail("%s 未指定 AppIcon" % name)

# ---------- 3. 文件路径是否存在 ----------

app_dir = os.path.join(ROOT, "PlantWorkbench")
required_files = [
    "AppDelegate.swift",
    "Palette.swift",
    "PlantWorkbenchViewController.swift",
    "native-shim-ios.js",
    "Info.plist",
    "Assets.xcassets/Contents.json",
    "Assets.xcassets/AppIcon.appiconset/Contents.json",
    "Assets.xcassets/AccentColor.colorset/Contents.json",
    "www/index.html",
    "www/manifest.webmanifest",
    "www/sw.js",
    "www/icon-192.png",
    "www/icon-512.png",
]
for relative in required_files:
    if not os.path.isfile(os.path.join(app_dir, relative.replace("/", os.sep))):
        fail("缺少文件: PlantWorkbench/%s" % relative)

# ---------- 4. Info.plist ----------

plist_path = os.path.join(app_dir, "Info.plist")
if os.path.isfile(plist_path):
    try:
        with open(plist_path, "rb") as handle:
            info = plistlib.load(handle)
        notes.append("Info.plist 解析通过（%d 个键）" % len(info))
    except Exception as exc:  # noqa: BLE001
        fail("Info.plist 解析失败: %s" % exc)
        info = {}
    for key in ("CFBundleIdentifier", "CFBundleShortVersionString", "CFBundleVersion",
                "UILaunchScreen", "UISupportedInterfaceOrientations",
                "UIViewControllerBasedStatusBarAppearance", "NSPhotoLibraryUsageDescription",
                "NSCameraUsageDescription"):
        if key not in info:
            fail("Info.plist 缺少 %s" % key)
    if info.get("CFBundleDisplayName") != "赛博养花工作台":
        fail("CFBundleDisplayName 不是「赛博养花工作台」")

# ---------- 5. 图标清单 ----------

appicon_dir = os.path.join(app_dir, "Assets.xcassets", "AppIcon.appiconset")
contents_path = os.path.join(appicon_dir, "Contents.json")
if os.path.isfile(contents_path):
    with open(contents_path, "r", encoding="utf-8") as handle:
        contents = json.load(handle)
    entries = contents.get("images", [])
    if len(entries) != 9:
        fail("AppIcon 期望 9 张图，实际 %d" % len(entries))
    has_marketing = False
    for entry in entries:
        filename = entry.get("filename")
        if not filename:
            fail("AppIcon 有条目缺少 filename")
            continue
        if not os.path.isfile(os.path.join(appicon_dir, filename)):
            fail("AppIcon 图片缺失: %s" % filename)
        if entry.get("size") == "1024x1024":
            has_marketing = True
        if entry.get("idiom") == "iphone" and entry.get("scale") not in ("2x", "3x"):
            fail("AppIcon 条目 scale 异常: %s" % entry.get("scale"))
    if not has_marketing:
        fail("AppIcon 缺少 1024x1024 商店图标")

# ---------- 6. scheme ----------

scheme_path = os.path.join(ROOT, "PlantWorkbench.xcodeproj", "xcshareddata", "xcschemes",
                           "PlantWorkbench.xcscheme")
if not os.path.isfile(scheme_path):
    fail("缺少共享 scheme")
else:
    try:
        tree = ET.parse(scheme_path)
        refs = tree.findall(".//BuildableReference")
        if not refs:
            fail("scheme 里没有 BuildableReference")
        for ref in refs:
            if ref.get("BlueprintIdentifier") not in objects:
                fail("scheme 引用了不存在的目标 %s" % ref.get("BlueprintIdentifier"))
            if ref.get("ReferencedContainer") != "container:PlantWorkbench.xcodeproj":
                fail("scheme 的 ReferencedContainer 不对: %s" % ref.get("ReferencedContainer"))
        notes.append("scheme 解析通过（%d 个 BuildableReference）" % len(refs))
    except Exception as exc:  # noqa: BLE001
        fail("scheme 解析失败: %s" % exc)

# ---------- 7. 网页资源是否齐全 ----------

www_dir = os.path.join(app_dir, "www")
index_path = os.path.join(www_dir, "index.html")
if os.path.isfile(index_path):
    if os.path.getsize(index_path) < 100000:
        fail("www/index.html 大小异常（%d 字节）" % os.path.getsize(index_path))
    with open(index_path, "r", encoding="utf-8", errors="replace") as handle:
        head = handle.read(4000)
    if "赛博养花工作台" not in head:
        fail("www/index.html 看起来不是养花工作台页面")

# ---------- 输出 ----------

print("== 校验 %s" % ROOT)
for note in notes:
    print("  ok  ", note)
if errors:
    print("\n!! %d 个问题:" % len(errors))
    for item in errors:
        print("   -", item)
    sys.exit(1)
print("\n全部检查通过")
