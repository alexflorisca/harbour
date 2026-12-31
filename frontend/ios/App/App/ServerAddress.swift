import Capacitor
import UIKit

/// The Harbour server this app opens. The build can set a default (HARBOUR_SERVER_URL); the person can change it in
/// Settings, or when the server can't be reached, and their choice is kept on the phone.
final class ServerAddress: ObservableObject {
    static let shared = ServerAddress()

    private static let key = "server"
    private static let pattern = "https://harbour.example.com"

    @Published private(set) var restarts = 0

    private let builtIn = InstanceDescriptor().serverURL

    /// The hosts this copy of the app is bound to, or nil when it was built for no server in particular. See
    /// scripts/bind-server.sh.
    let bound = Bundle.main.object(forInfoDictionaryKey: "WKAppBoundDomains") as? [String]

    /// The address in use, or nil when none is set yet.
    var url: String? {
        // One chosen in a copy of the app that wasn't bound to a server, or was to another, wouldn't open in this one.
        guard let saved = UserDefaults.standard.string(forKey: Self.key), allows(saved) else { return builtIn }
        return saved
    }

    func restart() {
        restarts += 1
    }

    /// Asks for the address, and opens it.
    func ask(over controller: UIViewController?, text: String? = nil, problem: String? = nil) {
        let alert = UIAlertController(
            title: "Server address",
            message: problem ?? "The https address you open Harbour at in a browser.",
            preferredStyle: .alert
        )
        alert.addTextField { field in
            field.text = text ?? self.url
            field.placeholder = Self.pattern
            field.keyboardType = .URL
            field.textContentType = .URL
            field.autocapitalizationType = .none
            field.autocorrectionType = .no
            field.clearButtonMode = .whileEditing
        }
        alert.addAction(UIAlertAction(title: "Cancel", style: .cancel))
        let connect = UIAlertAction(title: "Connect", style: .default) { [weak controller, weak alert] _ in
            let typed = alert?.textFields?.first?.text ?? ""
            guard let url = Self.clean(typed) else {
                return self.ask(over: controller, text: typed, problem: "That isn’t an https address, such as \(Self.pattern).")
            }
            guard self.allows(url) else {
                return self.ask(over: controller, text: typed, problem: "This copy of the app was built for one server. To use another, build it again with that server’s address.")
            }
            UserDefaults.standard.set(url, forKey: Self.key)
            self.restart()
        }
        alert.addAction(connect)
        alert.preferredAction = connect
        controller?.present(alert, animated: true)
    }

    private func allows(_ url: String) -> Bool {
        guard let bound else { return true }
        return URL(string: url)?.host.map(bound.contains) ?? false
    }

    /// The server's part of an address, without the page it was copied from, or nil unless it is an https address.
    static func clean(_ text: String) -> String? {
        var url = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if !url.contains("://") { url = "https://" + url }
        // The web view compares addresses as text, and gives them back in small letters.
        guard let parts = URLComponents(string: url), let scheme = parts.scheme?.lowercased(),
              let host = parts.host?.lowercased(), !host.isEmpty
        else { return nil }
        var secure = scheme == "https"
        #if targetEnvironment(simulator)
        // A server on the Mac that runs the simulator.
        if scheme == "http", host == "localhost" { secure = true }
        #endif
        guard secure else { return nil }
        var server = URLComponents()
        server.scheme = scheme
        server.host = host
        server.port = parts.port
        return server.string
    }
}
