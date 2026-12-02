import UIKit
import WebKit

/// 把打包进 App 的离线网页装进 WKWebView，并补上网页自己办不到的能力：
///
/// 1. 「导出备份」原本是 Blob + `<a download>`，iOS 的 WKWebView 不会落盘，
///    这里接管后写成临时文件，再弹系统分享面板（可「存储到文件」/ AirDrop / 微信 / 邮件）。
/// 2. 「导入备份」「选择照片」用 WKWebView 自带的文件与照片选择器（iOS 14.5 起原生支持）。
/// 3. 安全区、状态栏、下拉回弹、内存回收等观感与稳定性处理。
final class PlantWorkbenchViewController: UIViewController {

    private static let bridgeName = "plantBridge"
    private static let shareFolderName = "PlantWorkbenchShare"

    private var webView: WKWebView!
    private var didInjectShim = false
    private var toastLabel: InsetLabel?
    private var toastWorkItem: DispatchWorkItem?

    override var preferredStatusBarStyle: UIStatusBarStyle { .darkContent }

    // MARK: - 生命周期

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = Palette.background
        setUpWebView()
        loadBundledSite()
    }

    private func setUpWebView() {
        let configuration = WKWebViewConfiguration()
        // 必须用持久化的数据存储，否则 localStorage 每次启动都是空的
        configuration.websiteDataStore = .default()
        configuration.defaultWebpagePreferences.allowsContentJavaScript = true
        configuration.allowsInlineMediaPlayback = true
        configuration.allowsPictureInPictureMediaPlayback = false
        configuration.userContentController.add(WeakScriptMessageHandler(target: self),
                                               name: Self.bridgeName)

        let webView = WKWebView(frame: .zero, configuration: configuration)
        webView.translatesAutoresizingMaskIntoConstraints = false
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.isOpaque = false
        webView.backgroundColor = .clear
        webView.scrollView.backgroundColor = .clear
        webView.scrollView.bounces = false
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        webView.allowsBackForwardNavigationGestures = false
        webView.allowsLinkPreview = false

        view.addSubview(webView)
        NSLayoutConstraint.activate([
            webView.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor),
            webView.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor),
            webView.leadingAnchor.constraint(equalTo: view.safeAreaLayoutGuide.leadingAnchor),
            webView.trailingAnchor.constraint(equalTo: view.safeAreaLayoutGuide.trailingAnchor)
        ])
        self.webView = webView
    }

    /// 网页本体以「文件夹引用」的形式打进 App 包（PlantWorkbench.app/www/）。
    private func loadBundledSite() {
        guard let wwwDirectory = Bundle.main.url(forResource: "www", withExtension: nil) else {
            showAlert(title: "资源缺失", message: "App 包里没有找到 www 目录，请重新打包。")
            return
        }
        let indexURL = wwwDirectory.appendingPathComponent("index.html")
        guard FileManager.default.fileExists(atPath: indexURL.path) else {
            showAlert(title: "资源缺失", message: "www 目录里没有 index.html，请重新打包。")
            return
        }
        webView.loadFileURL(indexURL, allowingReadAccessTo: wwwDirectory)
    }

    // MARK: - 注入桥接脚本

    private func injectShimIfNeeded() {
        guard !didInjectShim else { return }
        guard let shimURL = Bundle.main.url(forResource: "native-shim-ios", withExtension: "js"),
              let shim = try? String(contentsOf: shimURL, encoding: .utf8) else {
            return
        }
        didInjectShim = true
        webView.evaluateJavaScript(shim, completionHandler: nil)
    }

    // MARK: - 导出：写临时文件 + 系统分享面板

    private func handleSaveFile(base64: String, fileName: String) {
        guard let data = Data(base64Encoded: base64, options: .ignoreUnknownCharacters), !data.isEmpty else {
            showToast("导出失败：内容为空")
            return
        }
        guard let fileURL = writeShareFile(data: data, fileName: fileName) else {
            showToast("导出失败：无法写入临时文件")
            return
        }
        presentShareSheet(for: fileURL)
    }

    private func writeShareFile(data: Data, fileName: String) -> URL? {
        let manager = FileManager.default
        let folder = manager.temporaryDirectory.appendingPathComponent(Self.shareFolderName, isDirectory: true)
        do {
            try manager.createDirectory(at: folder, withIntermediateDirectories: true)
            // 清掉上次导出的残留，避免分享面板里堆一长串旧文件
            if let leftovers = try? manager.contentsOfDirectory(at: folder, includingPropertiesForKeys: nil) {
                for leftover in leftovers {
                    try? manager.removeItem(at: leftover)
                }
            }
            let target = folder.appendingPathComponent(sanitize(fileName: fileName))
            try data.write(to: target, options: .atomic)
            return target
        } catch {
            return nil
        }
    }

    private func presentShareSheet(for fileURL: URL) {
        let activity = UIActivityViewController(activityItems: [fileURL], applicationActivities: nil)
        if let popover = activity.popoverPresentationController {
            popover.sourceView = view
            popover.sourceRect = CGRect(x: view.bounds.midX, y: view.bounds.maxY - 90, width: 1, height: 1)
            popover.permittedArrowDirections = []
        }
        activity.completionWithItemsHandler = { [weak self] _, completed, _, _ in
            if completed {
                self?.showToast("已导出 \(fileURL.lastPathComponent)")
            }
        }
        present(activity, animated: true)
    }

    private func sanitize(fileName: String) -> String {
        var name = fileName.trimmingCharacters(in: .whitespacesAndNewlines)
        if name.isEmpty {
            name = "plant-workbench-export.json"
        }
        let illegal = CharacterSet(charactersIn: "\\/:*?\"<>|\r\n")
        name = name.components(separatedBy: illegal).joined(separator: "_")
        if name.count > 120 {
            name = String(name.suffix(120))
        }
        return name
    }

    // MARK: - 轻提示 / 错误弹窗

    private func showToast(_ message: String) {
        guard !message.isEmpty else { return }
        toastWorkItem?.cancel()
        toastLabel?.removeFromSuperview()

        let label = InsetLabel()
        label.translatesAutoresizingMaskIntoConstraints = false
        label.text = message
        label.font = .systemFont(ofSize: 14, weight: .medium)
        label.textColor = .white
        label.numberOfLines = 0
        label.textAlignment = .center
        label.backgroundColor = UIColor(red: 0.20, green: 0.22, blue: 0.17, alpha: 0.94)
        label.layer.cornerRadius = 14
        label.layer.masksToBounds = true
        label.alpha = 0
        view.addSubview(label)
        toastLabel = label

        NSLayoutConstraint.activate([
            label.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            label.bottomAnchor.constraint(equalTo: view.safeAreaLayoutGuide.bottomAnchor, constant: -28),
            label.leadingAnchor.constraint(greaterThanOrEqualTo: view.leadingAnchor, constant: 28),
            label.trailingAnchor.constraint(lessThanOrEqualTo: view.trailingAnchor, constant: -28)
        ])

        UIView.animate(withDuration: 0.18) {
            label.alpha = 1
        }

        let workItem = DispatchWorkItem { [weak self] in
            guard let label = self?.toastLabel else { return }
            UIView.animate(withDuration: 0.25, animations: {
                label.alpha = 0
            }, completion: { _ in
                label.removeFromSuperview()
            })
        }
        toastWorkItem = workItem
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.4, execute: workItem)
    }

    private func showAlert(title: String, message: String) {
        let alert = UIAlertController(title: title, message: message, preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "好", style: .default))
        present(alert, animated: true)
    }
}

// MARK: - WKScriptMessageHandler

extension PlantWorkbenchViewController: WKScriptMessageHandler {

    func userContentController(_ userContentController: WKUserContentController,
                              didReceive message: WKScriptMessage) {
        guard message.name == Self.bridgeName,
              let body = message.body as? [String: Any],
              let action = body["action"] as? String else {
            return
        }
        switch action {
        case "saveFile":
            handleSaveFile(base64: body["base64"] as? String ?? "",
                           fileName: body["name"] as? String ?? "plant-workbench-export.json")
        case "toast":
            showToast(body["message"] as? String ?? "")
        default:
            break
        }
    }
}

// MARK: - WKNavigationDelegate

extension PlantWorkbenchViewController: WKNavigationDelegate {

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        injectShimIfNeeded()
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        reportLoadFailure(error)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!,
                 withError error: Error) {
        reportLoadFailure(error)
    }

    /// 被系统回收后（内存吃紧）自动恢复，而不是留一片白
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        didInjectShim = false
        loadBundledSite()
    }

    private func reportLoadFailure(_ error: Error) {
        let nsError = error as NSError
        if nsError.domain == NSURLErrorDomain && nsError.code == NSURLErrorCancelled {
            return
        }
        showAlert(title: "页面加载失败", message: nsError.localizedDescription)
    }
}

// MARK: - WKUIDelegate

extension PlantWorkbenchViewController: WKUIDelegate {

    /// 页面里如果出现 target=_blank，交给系统浏览器
    func webView(_ webView: WKWebView,
                 createWebViewWith configuration: WKWebViewConfiguration,
                 for navigationAction: WKNavigationAction,
                 windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = navigationAction.request.url {
            UIApplication.shared.open(url)
        }
        return nil
    }
}

// MARK: - 小工具

/// 带内边距的 UILabel：Toast 需要气泡感，UILabel 本身不支持 padding
private final class InsetLabel: UILabel {

    private let insets = UIEdgeInsets(top: 10, left: 16, bottom: 10, right: 16)

    override func drawText(in rect: CGRect) {
        super.drawText(in: rect.inset(by: insets))
    }

    override var intrinsicContentSize: CGSize {
        let size = super.intrinsicContentSize
        return CGSize(width: size.width + insets.left + insets.right,
                      height: size.height + insets.top + insets.bottom)
    }

    override func sizeThatFits(_ size: CGSize) -> CGSize {
        let fitted = super.sizeThatFits(size)
        return CGSize(width: fitted.width + insets.left + insets.right,
                      height: fitted.height + insets.top + insets.bottom)
    }
}

/// 弱引用包装，避免 userContentController -> self 的循环引用
private final class WeakScriptMessageHandler: NSObject, WKScriptMessageHandler {

    private weak var target: WKScriptMessageHandler?

    init(target: WKScriptMessageHandler) {
        self.target = target
    }

    func userContentController(_ userContentController: WKUserContentController,
                              didReceive message: WKScriptMessage) {
        target?.userContentController(userContentController, didReceive: message)
    }
}
