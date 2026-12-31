import AppKit
import Carbon
import WebKit

/// The capture panel takes typing without bringing the main window forward, like Spotlight.
final class CapturePanel: NSPanel {
    override var canBecomeKey: Bool { true }

    /// Escape closes the panel even when the page doesn't handle it, such as on the sign-in screen.
    override func cancelOperation(_ sender: Any?) {
        orderOut(nil)
    }
}

/// Forwards messages from the capture page without the web view holding the delegate strongly.
final class MessageProxy: NSObject, WKScriptMessageHandler {
    weak var target: AppDelegate?

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard let body = message.body as? [String: Any], let type = body["type"] as? String else { return }
        let host = message.frameInfo.securityOrigin.host
        MainActor.assumeIsolated { target?.pageSent(type, body, from: host) }
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    private var server: URL!
    private var main: Browser!
    private var window: NSWindow!
    private var capture: Browser?
    private var panel: CapturePanel?
    private let proxy = MessageProxy()
    private var statusItem: NSStatusItem!
    private var pendingFiles: [URL] = []
    private var pendingLink: URL?
    private var meetings: Meetings!

    func applicationDidFinishLaunching(_ notification: Notification) {
        proxy.target = self
        NSApp.mainMenu = makeMenu()
        NSApp.servicesProvider = self
        NSUpdateDynamicServices()
        guard let url = Server.url ?? Server.ask() else {
            NSApp.terminate(nil)
            return
        }
        server = url
        meetings = Meetings(server: { [unowned self] in self.server }, page: { [unowned self] in self.main },
                            show: { [unowned self] in self.showMain() }, bringUp: { [unowned self] in self.bringUpMain() })
        makeWindow()
        makeStatusItem()
        HotKeys.shared.register(keyCode: kVK_ANSI_N, modifiers: controlKey | optionKey) { [weak self] in self?.showCapture() }
        HotKeys.shared.register(keyCode: kVK_ANSI_K, modifiers: controlKey | optionKey) { [weak self] in self?.showSearch() }
        if !pendingFiles.isEmpty {
            upload(pendingFiles)
            pendingFiles = []
        }
        if let link = pendingLink {
            openLink(link)
            pendingLink = nil
        }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showMain()
        return true
    }

    func application(_ application: NSApplication, open urls: [URL]) {
        let files = urls.filter(\.isFileURL)
        if server == nil { pendingFiles += files } else { upload(files) }
        if let link = urls.first(where: { $0.scheme == "recall" }) {
            if server == nil { pendingLink = link } else { openLink(link) }
        }
    }

    /// recall://capture, recall://search?q=… and recall://new, for Shortcuts, Raycast or Alfred. They only open
    /// windows, never save anything, since any web page can open a recall:// link.
    private func openLink(_ url: URL) {
        switch url.host {
        case "capture":
            showCapture()
        case "search":
            let q = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first { $0.name == "q" }?.value
            if let q, !q.isEmpty {
                var query = URLComponents()
                query.queryItems = [URLQueryItem(name: "q", value: q)]
                showMain()
                main.load("/\(query.string ?? "")")
            } else {
                showSearch()
            }
        case "new":
            newNote()
        default:
            showMain()
        }
    }

    // MARK: Main window

    private func makeWindow() {
        main = Browser(home: server, messages: proxy)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 820),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        window.title = "Harbour"
        window.contentView = main.webView
        window.delegate = self
        window.minSize = NSSize(width: 480, height: 400)
        window.center()
        window.setFrameAutosaveName("RecallMain")
        window.makeKeyAndOrderFront(nil)
    }

    /// Closing the window hides it, so the hotkeys and the page's state survive.
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if sender === window {
            window.orderOut(nil)
            return false
        }
        return true
    }

    @objc func showMain() {
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
    }

    /// Brings the window up over the others without taking the keyboard from the app in use, such as the call's.
    private func bringUpMain() {
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.orderFrontRegardless()
    }

    @objc func showSearch() {
        showMain()
        main.send("recall:search")
    }

    @objc func newNote() {
        showMain()
        main.webView.evaluateJavaScript(
            "window.dispatchEvent(new KeyboardEvent('keydown', {code: 'KeyN', key: 'n', altKey: true}))")
    }

    @objc func reload() {
        if let url = main.webView.url, Server.sameOrigin(url, server) { main.webView.reload() } else { main.load("/") }
    }

    @objc func goBack() { main.webView.goBack() }
    @objc func goForward() { main.webView.goForward() }
    @objc func zoomIn() { main.webView.pageZoom = min(main.webView.pageZoom + 0.1, 3) }
    @objc func zoomOut() { main.webView.pageZoom = max(main.webView.pageZoom - 0.1, 0.5) }
    @objc func zoomReset() { main.webView.pageZoom = 1 }

    @objc func changeServer() {
        NSApp.activate(ignoringOtherApps: true)
        guard let url = Server.ask(), url != server else { return }
        server = url
        window.contentView = nil
        main = Browser(home: url, messages: proxy)
        window.contentView = main.webView
        panel?.orderOut(nil)
        panel = nil
        capture = nil
        showMain()
    }

    // MARK: Quick capture

    @objc func showCapture() {
        if panel == nil {
            let browser = Browser(home: server, path: "/capture", messages: proxy)
            let p = CapturePanel(contentRect: NSRect(x: 0, y: 0, width: 560, height: 240),
                                 styleMask: [.titled, .closable, .resizable, .fullSizeContentView, .nonactivatingPanel],
                                 backing: .buffered, defer: false)
            p.title = "Quick note"
            p.titlebarAppearsTransparent = true
            p.titleVisibility = .hidden
            p.isMovableByWindowBackground = true
            p.level = .floating
            p.hidesOnDeactivate = false
            p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
            p.contentView = browser.webView
            p.delegate = self
            let remembered = UserDefaults.standard.string(forKey: "NSWindow Frame RecallCapture") != nil
            p.setFrameAutosaveName("RecallCapture")
            if !remembered { centre(p) }
            capture = browser
            panel = p
        }
        guard let panel, let capture else { return }
        panel.makeKeyAndOrderFront(nil)
        panel.makeFirstResponder(capture.webView)
        capture.send("recall:focus")
    }

    /// Puts the panel in the upper middle of the screen the mouse is on.
    private func centre(_ panel: NSPanel) {
        let mouse = NSEvent.mouseLocation
        guard let screen = NSScreen.screens.first(where: { $0.frame.contains(mouse) }) ?? NSScreen.main else { return }
        let area = screen.visibleFrame
        let size = panel.frame.size
        panel.setFrameOrigin(NSPoint(x: area.midX - size.width / 2, y: area.minY + area.height * 0.62))
    }

    /// A message from a page: the capture panel saving or closing, or the main window's meetings.
    func pageSent(_ type: String, _ body: [String: Any], from host: String) {
        // Only Harbour's own pages may ask for anything.
        guard host == server.host else { return }
        if ["meetings", "callStart", "callStop"].contains(type) { meetings.handle(body) } else { captureSent(type) }
    }

    func captureSent(_ type: String) {
        guard type == "saved" || type == "close" else { return }
        panel?.orderOut(nil)
        if type == "saved" { main.send("recall:refresh") }
    }

    func windowDidResignKey(_ notification: Notification) {
        if (notification.object as? NSPanel) === panel { panel?.orderOut(nil) }
    }

    // MARK: Dock drops

    private func upload(_ files: [URL]) {
        guard !files.isEmpty else { return }
        Task {
            do {
                let ids = try await Uploader.upload(files, to: server)
                showMain()
                main.load(ids.count == 1 ? "/?item=\(ids[0])" : "/")
            } catch {
                showMain()
                let alert = NSAlert()
                alert.messageText = "Couldn't add \(files.count == 1 ? files[0].lastPathComponent : "\(files.count) files")"
                alert.informativeText = error.localizedDescription
                alert.runModal()
            }
        }
    }

    // MARK: Services menu

    /// "Save to Harbour" in any app's Services menu: selected text becomes a note, a link saves the page.
    @objc func saveToRecall(_ pboard: NSPasteboard, userData: String?, error: AutoreleasingUnsafeMutablePointer<NSString>) {
        guard let server else { return }
        let text = (pboard.string(forType: .string) ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let link = pboard.string(forType: .URL) ?? (text.range(of: #"^https?://\S+$"#, options: .regularExpression) != nil ? text : nil)
        guard link != nil || !text.isEmpty else { return }
        Task {
            do {
                if let link {
                    _ = try await Uploader.post("api/clip", ["url": link], to: server)
                } else {
                    _ = try await Uploader.post("api/items", ["body_html": Self.paragraphs(text)], to: server)
                }
                main.send("recall:refresh")
                flashSaved()
            } catch {
                let alert = NSAlert()
                alert.messageText = "Couldn't save to Harbour"
                alert.informativeText = error.localizedDescription
                NSApp.activate(ignoringOtherApps: true)
                alert.runModal()
            }
        }
    }

    private static func paragraphs(_ text: String) -> String {
        let escaped = text.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;")
            .replacingOccurrences(of: ">", with: "&gt;")
        return escaped.components(separatedBy: "\n\n").filter { !$0.isEmpty }
            .map { "<p>\($0.replacingOccurrences(of: "\n", with: "<br>"))</p>" }.joined()
    }

    /// Shows a tick in the menu bar for a moment, so a save from another app is confirmed without stealing focus.
    private func flashSaved() {
        let original = statusItem.button?.image
        statusItem.button?.image = NSImage(systemSymbolName: "checkmark.circle.fill", accessibilityDescription: "Saved")
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { [weak self] in
            self?.statusItem.button?.image = original
        }
    }

    // MARK: Menus

    private func makeStatusItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.squareLength)
        statusItem.button?.image = NSImage(systemSymbolName: "sailboat", accessibilityDescription: "Harbour")
        let menu = NSMenu()
        menu.addItem(item("Quick Note", #selector(showCapture), "n", [.control, .option]))
        menu.addItem(item("Search", #selector(showSearch), "k", [.control, .option]))
        menu.addItem(item("Open Harbour", #selector(showMain)))
        menu.addItem(.separator())
        menu.addItem(item("Server Address…", #selector(changeServer)))
        menu.addItem(item("Quit Harbour", #selector(NSApplication.terminate(_:)), "q"))
        statusItem.menu = menu
    }

    private func item(_ title: String, _ action: Selector, _ key: String = "",
                      _ modifiers: NSEvent.ModifierFlags = .command) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: key)
        item.keyEquivalentModifierMask = modifiers
        return item
    }

    private func makeMenu() -> NSMenu {
        let bar = NSMenu()
        @discardableResult
        func submenu(_ title: String, _ items: [NSMenuItem]) -> NSMenu {
            let menu = NSMenu(title: title)
            items.forEach(menu.addItem)
            let holder = NSMenuItem()
            holder.submenu = menu
            bar.addItem(holder)
            return menu
        }
        submenu("Harbour", [
            item("About Harbour", #selector(NSApplication.orderFrontStandardAboutPanel(_:))),
            .separator(),
            item("Server Address…", #selector(changeServer), ","),
            .separator(),
            item("Hide Harbour", #selector(NSApplication.hide(_:)), "h"),
            item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
            item("Show All", #selector(NSApplication.unhideAllApplications(_:))),
            .separator(),
            item("Quit Harbour", #selector(NSApplication.terminate(_:)), "q"),
        ])
        submenu("File", [
            item("New Note", #selector(newNote), "n"),
            item("Quick Note", #selector(showCapture), "n", [.control, .option]),
            .separator(),
            item("Close Window", #selector(NSWindow.performClose(_:)), "w"),
        ])
        submenu("Edit", [
            item("Undo", Selector(("undo:")), "z"),
            item("Redo", Selector(("redo:")), "z", [.command, .shift]),
            .separator(),
            item("Cut", #selector(NSText.cut(_:)), "x"),
            item("Copy", #selector(NSText.copy(_:)), "c"),
            item("Paste", #selector(NSText.paste(_:)), "v"),
            item("Paste and Match Style", #selector(NSTextView.pasteAsPlainText(_:)), "v", [.command, .option, .shift]),
            item("Select All", #selector(NSText.selectAll(_:)), "a"),
        ])
        submenu("View", [
            item("Reload", #selector(reload), "r"),
            .separator(),
            item("Actual Size", #selector(zoomReset), "0"),
            item("Zoom In", #selector(zoomIn), "="),
            item("Zoom Out", #selector(zoomOut), "-"),
            .separator(),
            item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control]),
        ])
        submenu("Go", [
            item("Back", #selector(goBack), "["),
            item("Forward", #selector(goForward), "]"),
            item("Search", #selector(showSearch), "k", [.control, .option]),
        ])
        let windowMenu = submenu("Window", [
            item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
            item("Zoom", #selector(NSWindow.performZoom(_:))),
            .separator(),
            item("Harbour", #selector(showMain), "1"),
        ])
        NSApp.windowsMenu = windowMenu
        return bar
    }
}
