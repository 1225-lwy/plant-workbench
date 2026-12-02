import UIKit

/// 用纯代码搭建窗口，不依赖 Storyboard，减少工程出错的环节。
@main
final class AppDelegate: UIResponder, UIApplicationDelegate {

    var window: UIWindow?

    func application(_ application: UIApplication,
                     didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        let window = UIWindow(frame: UIScreen.main.bounds)
        window.backgroundColor = Palette.background
        window.rootViewController = PlantWorkbenchViewController()
        self.window = window
        window.makeKeyAndVisible()
        return true
    }
}
