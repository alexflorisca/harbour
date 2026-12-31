import Capacitor

/// Passes what was chosen by holding the app's icon ("note", "scan" and the like, from Info.plist) to the web app as an
/// "action" event, kept until it listens, so one that starts the app isn't lost.
@objc(QuickActionPlugin)
final class QuickActionPlugin: CAPPlugin, CAPBridgedPlugin {
    let identifier = "QuickActionPlugin"
    let jsName = "QuickAction"
    let pluginMethods: [CAPPluginMethod] = []

    private static weak var running: QuickActionPlugin?
    private static var waiting: String?

    static func run(_ action: String) {
        if let running { running.send(action) } else { waiting = action }
    }

    override func load() {
        Self.running = self
        if let action = Self.waiting { send(action) }
        Self.waiting = nil
    }

    private func send(_ action: String) {
        notifyListeners("action", data: ["action": action], retainUntilConsumed: true)
    }
}
