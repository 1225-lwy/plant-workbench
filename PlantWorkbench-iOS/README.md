# 赛博养花工作台 · iOS 打包工程

同一份 `../index.html` 套进原生 WKWebView 外壳的 Xcode 工程。
**注意：iOS 的可安装包（IPA）只能在 macOS + Xcode 上生成**，因为 iPhone 的编译器、SDK 和签名工具只有苹果发布 macOS 版本。所以这里交付的是「工程 + 云端构建流水线」，而不是一个现成的 IPA。怎么把它变成手机上的图标，见顶层 [`../iOS-安装说明.md`](../iOS-安装说明.md)。

## 目录结构

```
ios-pack/
├─ PlantWorkbench.xcodeproj/
│  ├─ project.pbxproj                     工程文件（手写，已被校验脚本解析通过）
│  └─ xcshareddata/xcschemes/             共享 scheme（xcodebuild -scheme 要靠它）
├─ PlantWorkbench/
│  ├─ AppDelegate.swift                   纯代码起窗口，不依赖 Storyboard
│  ├─ Palette.swift                       和网页一致的米色/绿色
│  ├─ PlantWorkbenchViewController.swift  原生壳（WKWebView + 导出分享 + 安全区）
│  ├─ native-shim-ios.js                  注入页面的桥接脚本
│  ├─ Info.plist                          显示名、启动屏、方向、相机/相册说明
│  ├─ Assets.xcassets/AppIcon.appiconset/ 9 张图标（含 1024 商店图）
│  └─ www/                                网页本体（index.html 等，原样拷入）
├─ project.yml                            备用：没有 pbxproj 时用 XcodeGen 重新生成
├─ .github/workflows/build-ipa.yml        云端 macOS 构建未签名 IPA
└─ tools/
   ├─ lint_ios_project.py                 校验 pbxproj/plist/图标/scheme 结构
   ├─ lint_yaml_subset.py                 校验 workflow 与 project.yml 缩进结构
   ├─ test_ios_shim.js                    用打桩 DOM 跑导出桥接逻辑的断言
   └─ make_ios_icons.py                   从 ../icon-512.png 生成全套图标
```

## 原生壳做了什么

**1. 网页以「文件夹引用」打进 App 包**
`PlantWorkbench/www/` 在 Xcode 里是一个蓝色文件夹（folder reference），整目录被拷进
`PlantWorkbench.app/www/`，运行时用 `loadFileURL(_:allowingReadAccessTo:)` 加载。
好处是网页文件增删不用改工程，重新构建即可。

**2. localStorage 必须显式用持久化数据存储**
`WKWebViewConfiguration.websiteDataStore` 这里显式设为 `.default()`。
养花数据（`cyber-plant-workbench-v2`）就存在这个源下；如果沿用非持久化存储，每次冷启动数据都会空。

**3. 「导出备份」改成系统分享面板**
网页里是 `Blob + <a download>`，WKWebView 不会落盘。
`native-shim-ios.js` 劫持这次点击 → `FileReader` 转 base64 → `webkit.messageHandlers.plantBridge`
→ 原生写临时文件 → 弹 `UIActivityViewController`，可以「存储到文件」、AirDrop、微信、邮件。

**4. 修掉 iOS 文件选择器的坑**
`<input type="file" accept="application/json">` 会让系统文件选择器把 `.json` 置灰。
注入脚本会给「非图片」的文件输入去掉 `accept`，保证备份一定选得到；图片输入保持 `image/*`，
用系统照片选择器（`NSCameraUsageDescription` / `NSPhotoLibraryUsageDescription` 已在 Info.plist 里说明用途）。

## 构建

### 有 Mac

```bash
# 打开工程，选自己的 Team，直接 Run / Archive
open PlantWorkbench.xcodeproj

# 或者命令行（不签名，仅验证能否编译）
xcodebuild -project PlantWorkbench.xcodeproj -scheme PlantWorkbench \
  -configuration Release -destination 'generic/platform=iOS' \
  CODE_SIGNING_ALLOWED=NO build
```

### 没 Mac：云端 macOS

把本目录内容推到 GitHub 仓库根目录（`.github/workflows/` 要在根上），
Actions 里跑 `build-ios-ipa`，产物是 `PlantWorkbench-unsigned.ipa`，下载后在 Windows 用
Sideloadly / AltStore 用自己的 Apple ID 签名安装。

### 在 Windows 上能跑的校验

```powershell
$py = "python"   # 任意 Python 3
$node = "node"

& $py -X utf8 tools\lint_ios_project.py      # pbxproj 解析、UUID 引用、资源/源文件挂载、plist、图标、scheme
& $py -X utf8 tools\lint_yaml_subset.py      # workflow / project.yml 的 YAML 结构
& $node tools\test_ios_shim.js               # 导出桥接逻辑（打桩 DOM 的断言测试）
```

## 已验证 / 未验证

已经验证（Windows 上可自动完成）：

- `project.pbxproj` 能被 OpenStep plist 解析器完整解析，28 个对象、UUID 引用无悬空
- Sources 阶段挂着 3 个 Swift 文件，Resources 阶段挂着 `www`、`Assets.xcassets`、`native-shim-ios.js`
- `Info.plist` 合法，含必需键（启动屏、方向、状态栏、相机/相册文案）
- 9 张 AppIcon 齐全且无透明通道，含 1024×1024 商店图标
- scheme 引用的目标 UUID 存在
- `native-shim-ios.js` 通过 Node 语法检查，并在打桩 DOM 下跑通：Blob 导出 → base64 → 桥接消息、
  data URL 导出、普通链接不受影响、非法文件名清洗
- 网页资源（`www/index.html` 等）与安卓包使用的是同一份文件

**没有验证**（Windows 上无法做）：

- Swift 代码没有经过编译器检查（Swift 工具链只在 macOS 上）。第一次在 Mac 或 CI 上编译时，
  如果有报错，把 `xcodebuild` 日志发我，我按报错改。
- 没有在真机/模拟器上跑过（同理）。
- CI workflow 没有在 GitHub 上实际触发过。

## 常见改动

| 想改什么 | 改哪里 |
| --- | --- |
| 网页内容 | 把新的 `index.html` 等拷进 `PlantWorkbench/www/`，重新构建 |
| 版本号 | `project.pbxproj` 里两处 `MARKETING_VERSION` / `CURRENT_PROJECT_VERSION`（或用 Xcode 改） |
| 包名 | 两处 `PRODUCT_BUNDLE_IDENTIFIER`；首次安装若提示冲突，改成 `com.你的名字.plantworkbench` |
| 应用显示名 | `PlantWorkbench/Info.plist` 的 `CFBundleDisplayName` |
| 图标 | 改 `../icon-512.png` 后跑 `tools/make_ios_icons.py` |
| 支持 iPad | `TARGETED_DEVICE_FAMILY` 改成 `1,2`，并补 iPad 图标与方向 |

## 数据与备份（iOS 与安卓的差别）

- 数据同样只在本机：存在 App 的 WKWebView `localStorage`，删除 App 即消失。
- 导出备份**不会**直接落到某个「下载」目录，而是弹系统分享面板，选「存储到文件」即可存进
  「文件」App（可再放 iCloud Drive）。这是 iOS 的沙盒规则决定的，无法像安卓那样直写公共目录。
- 换手机：旧机导出 JSON → 传到新机 → 「养花报告 → 导入备份」。
- 免费 Apple ID 自签的 App 每 7 天要重新签一次，**重新签名会覆盖安装，数据会保留**；
  但如果先删掉 App 再装，数据就没了，重新签名前别卸载。
