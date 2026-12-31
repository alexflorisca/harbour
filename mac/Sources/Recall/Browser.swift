import AppKit
import WebKit

/// A web view showing the Harbour server, with the behaviour a native window needs: other sites open in the default
/// browser, file pickers, downloads, the microphone for voice memos, and JavaScript dialogs.
@MainActor
final class Browser: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    let webView: WKWebView
    let home: URL

    init(home: URL, path: String = "/", messages: WKScriptMessageHandler? = nil) {
        self.home = home
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .default()
        config.applicationNameForUserAgent = "RecallMac"
        config.preferences.isElementFullscreenEnabled = true
        if let messages {
            config.userContentController.add(messages, name: "recall")
            // Tells the page what this app can do that a browser can't, so an older app is never asked for more.
            config.userContentController.addUserScript(WKUserScript(
                source: "window.harbourMac = {meetings: 2}", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        }
        webView = WKWebView(frame: .zero, configuration: config)
        super.init()
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.allowsBackForwardNavigationGestures = true
        webView.setValue(false, forKey: "drawsBackground")
        load(path)
    }

    func load(_ path: String) {
        if let url = URL(string: path, relativeTo: home) {
            webView.load(URLRequest(url: url))
        }
    }

    func send(_ event: String) {
        webView.evaluateJavaScript("window.dispatchEvent(new Event('\(event)'))")
    }

    /// Hands a link to the default browser or mail app. Only web and mail links: a page must never be able to make
    /// the system open a local file or launch an app through a custom scheme.
    private func openOutside(_ url: URL) {
        if ["http", "https", "mailto", "tel"].contains(url.scheme?.lowercased()) {
            NSWorkspace.shared.open(url)
        }
    }

    /// Downloads are only accepted from the Harbour server itself (including blobs the page made).
    private func fromServer(_ url: URL?) -> Bool {
        guard let url else { return false }
        if url.scheme == "blob", let inner = URL(string: String(url.absoluteString.dropFirst("blob:".count))) {
            return Server.sameOrigin(inner, home)
        }
        return Server.sameOrigin(url, home)
    }

    // MARK: Navigation

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if action.shouldPerformDownload {
            return decisionHandler(fromServer(action.request.url) ? .download : .cancel)
        }
        guard let url = action.request.url else { return decisionHandler(.allow) }
        let mainFrame = action.targetFrame?.isMainFrame ?? true
        if ["http", "https"].contains(url.scheme), mainFrame, !Server.sameOrigin(url, home) {
            // Sign-in pages such as Google's refuse embedded web views, and other sites belong in the browser anyway.
            openOutside(url)
            return decisionHandler(.cancel)
        }
        if ["mailto", "tel"].contains(url.scheme) {
            openOutside(url)
            return decisionHandler(.cancel)
        }
        let local = ["http", "https", "about", "blob", "data"].contains(url.scheme?.lowercased())
        decisionHandler(local ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        let disposition = (response.response as? HTTPURLResponse)?.value(forHTTPHeaderField: "Content-Disposition") ?? ""
        if !response.canShowMIMEType || disposition.lowercased().hasPrefix("attachment") {
            return decisionHandler(fromServer(response.response.url) ? .download : .cancel)
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) {
        download.delegate = self
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        // Cancelled loads and ones turned into downloads or handed to the browser also land here.
        let e = error as NSError
        guard e.domain == NSURLErrorDomain, e.code != NSURLErrorCancelled else { return }
        let html = """
        <body style="font: 14px -apple-system; color: #888; display: grid; place-items: center; height: 90vh; text-align: center">
        <div><p style="font-size: 17px; color: #555">Can't reach Harbour at \(home.absoluteString)</p>
        <p>\(error.localizedDescription)</p><p>Check the server is running, then press ⌘R.</p></div></body>
        """
        webView.loadHTMLString(html, baseURL: nil)
    }

    // MARK: Downloads

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String,
                  completionHandler: @escaping (URL?) -> Void) {
        let folder = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
        let name = (suggestedFilename as NSString).deletingPathExtension
        let ext = (suggestedFilename as NSString).pathExtension
        var target = folder.appendingPathComponent(suggestedFilename)
        var n = 2
        while FileManager.default.fileExists(atPath: target.path) {
            target = folder.appendingPathComponent(ext.isEmpty ? "\(name) \(n)" : "\(name) \(n).\(ext)")
            n += 1
        }
        completionHandler(target)
    }

    func downloadDidFinish(_ download: WKDownload) {
        if let path = download.progress.fileURL?.path {
            // Makes the Downloads stack in the Dock bounce, as Safari does.
            DistributedNotificationCenter.default().post(name: .init("com.apple.DownloadFileFinished"), object: path)
        }
    }

    // MARK: Windows, pickers, permissions, dialogs

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url {
            if Server.sameOrigin(url, home) { webView.load(action.request) } else { openOutside(url) }
        }
        return nil
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.begin { completionHandler($0 == .OK ? panel.urls : nil) }
    }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo,
                 type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(origin.host == home.host ? .grant : .deny)
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping () -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.runModal()
        completionHandler()
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (Bool) -> Void) {
        let alert = NSAlert()
        alert.messageText = message
        alert.addButton(withTitle: "OK")
        alert.addButton(withTitle: "Cancel")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (String?) -> Void) {
        let alert = NSAlert()
        alert.messageText = prompt
        alert.addButton(withTitle: "OK")
        alert.addButton(withTitle: "Cancel")
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 280, height: 24))
        field.stringValue = defaultText ?? ""
        alert.accessoryView = field
        completionHandler(alert.runModal() == .alertFirstButtonReturn ? field.stringValue : nil)
    }
}
