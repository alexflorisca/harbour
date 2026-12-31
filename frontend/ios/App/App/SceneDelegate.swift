import UIKit

/// SwiftUI owns the window; this is only for what it doesn't pass on.
class SceneDelegate: UIResponder, UIWindowSceneDelegate {
    func windowScene(
        _ windowScene: UIWindowScene,
        performActionFor shortcutItem: UIApplicationShortcutItem,
        completionHandler: @escaping (Bool) -> Void
    ) {
        QuickActionPlugin.run(shortcutItem.type)
        completionHandler(true)
    }
}
