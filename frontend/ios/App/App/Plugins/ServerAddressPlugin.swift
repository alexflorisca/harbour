import Capacitor
import WebKit

/// Lets Settings show and change the server address the app opens.
@objc(ServerAddressPlugin)
final class ServerAddressPlugin: CAPPlugin, CAPBridgedPlugin {
    let identifier = "ServerAddressPlugin"
    let jsName = "ServerAddress"
    let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "get", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "change", returnType: CAPPluginReturnPromise),
    ]

    @objc func get(_ call: CAPPluginCall) {
        call.resolve(["url": ServerAddress.shared.url as Any? ?? NSNull()])
    }

    @objc func change(_ call: CAPPluginCall) {
        DispatchQueue.main.async { ServerAddress.shared.ask(over: self.bridge?.viewController) }
        call.resolve()
    }

    /// recall://server and recall://retry are the links on the pages the app itself holds (native-shell).
    @objc override func shouldOverrideLoad(_ navigationAction: WKNavigationAction) -> NSNumber? {
        guard let url = navigationAction.request.url, url.scheme == "recall" else { return nil }
        if url.host == "server" {
            ServerAddress.shared.ask(over: bridge?.viewController)
        } else {
            // After this has been answered, as it takes the web view that asked away.
            DispatchQueue.main.async { ServerAddress.shared.restart() }
        }
        return true
    }
}
