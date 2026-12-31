import AppKit

/// The Harbour server this app shows, chosen on first launch and changeable from the menu.
enum Server {
    private static let key = "serverURL"

    static var url: URL? {
        UserDefaults.standard.string(forKey: key).flatMap(URL.init(string:))
    }

    /// What the box starts with on first launch: the address this copy was built for (HARBOUR_SERVER_URL), if any.
    private static var defaultURL: String {
        (Bundle.main.object(forInfoDictionaryKey: "RecallDefaultServer") as? String).flatMap { $0.isEmpty ? nil : $0 }
            ?? "http://localhost:8000"
    }

    /// Asks for the server address. Returns the new address, or nil if cancelled.
    @MainActor
    static func ask() -> URL? {
        let alert = NSAlert()
        alert.messageText = "Harbour server"
        alert.informativeText = "The address you open Harbour at in a browser. Whoever invited you can tell you it."
        alert.addButton(withTitle: "Connect")
        alert.addButton(withTitle: "Cancel")
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 320, height: 24))
        field.stringValue = url?.absoluteString ?? defaultURL
        alert.accessoryView = field
        alert.window.initialFirstResponder = field
        while alert.runModal() == .alertFirstButtonReturn {
            var text = field.stringValue.trimmingCharacters(in: .whitespaces)
            while text.hasSuffix("/") { text.removeLast() }
            if let u = URL(string: text), ["http", "https"].contains(u.scheme), u.host != nil {
                UserDefaults.standard.set(text, forKey: key)
                return u
            }
            alert.informativeText = "That doesn't look like a web address. It should start with http:// or https://."
        }
        return nil
    }

    static func sameOrigin(_ a: URL, _ b: URL) -> Bool {
        a.scheme == b.scheme && a.host == b.host && a.port == b.port
    }
}
