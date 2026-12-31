import Capacitor
import UIKit

/// The web app from the Harbour server, with what the phone adds to it.
final class HarbourViewController: CAPBridgeViewController {
    override func instanceDescriptor() -> InstanceDescriptor {
        let descriptor = super.instanceDescriptor()
        descriptor.serverURL = ServerAddress.shared.url
        // With the list of bound addresses in the app, iOS gives plugins and offline opening only to a web view limited to it.
        descriptor.limitsNavigationsToAppBoundDomains = ServerAddress.shared.bound != nil
        return descriptor
    }

    override func capacitorDidLoad() {
        for plugin in [ServerAddressPlugin(), QuickActionPlugin(), DocumentCameraPlugin(), PhoneContactsPlugin(), SaveFilesPlugin()] as [CAPPlugin & CAPBridgedPlugin] {
            bridge?.registerPluginInstance(plugin)
        }
        // An iPhone has no back button: a swipe from the left edge does it.
        webView?.allowsBackForwardNavigationGestures = true
        webView?.backgroundColor = UIColor(named: "Launch")
        webView?.scrollView.backgroundColor = UIColor(named: "Launch")
    }
}
