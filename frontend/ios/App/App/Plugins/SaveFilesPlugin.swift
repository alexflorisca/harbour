import Capacitor
import QuickLook
import WebKit

/// Files from the Harbour server that would leave the page. One to download opens the share sheet, to save to Files or
/// send on, and one that opens in a window of its own is shown over the app: the browser, where such links go otherwise, isn't
/// signed in. The web app needs no call for this.
@objc(SaveFilesPlugin)
final class SaveFilesPlugin: CAPPlugin, CAPBridgedPlugin, QLPreviewControllerDataSource {
    let identifier = "SaveFilesPlugin"
    let jsName = "SaveFiles"
    let pluginMethods: [CAPPluginMethod] = []

    private var shown: URL?

    @objc override func shouldOverrideLoad(_ navigationAction: WKNavigationAction) -> NSNumber? {
        guard let url = navigationAction.request.url, let server = bridge?.config.serverURL,
              url.scheme == server.scheme, url.host == server.host, url.port == server.port
        else { return nil }
        let window = navigationAction.targetFrame == nil
        if url.path.hasPrefix("/api/") {
            let download = navigationAction.shouldPerformDownload || url.query?.contains("download=true") == true
            guard download || window else { return nil }
            fetch(url) { download ? self.share($0) : self.show($0) }
            return true
        }
        guard window else { return nil }
        // Harbour's own pages have no other window to open in.
        DispatchQueue.main.async { self.bridge?.webView?.load(URLRequest(url: url)) }
        return true
    }

    private func fetch(_ url: URL, then open: @escaping (URL) -> Void) {
        bridge?.webView?.configuration.websiteDataStore.httpCookieStore.getAllCookies { cookies in
            // The cookie store sends each only where it belongs, also when the server points elsewhere.
            let configuration = URLSessionConfiguration.ephemeral
            for cookie in cookies { configuration.httpCookieStorage?.setCookie(cookie) }
            let session = URLSession(configuration: configuration)
            session.downloadTask(with: url) { file, response, _ in
                let kept = (response as? HTTPURLResponse)?.statusCode == 200 ? file.flatMap { Self.keep($0, as: response?.suggestedFilename) } : nil
                DispatchQueue.main.async {
                    if let kept { open(kept) } else { self.failed() }
                }
            }.resume()
            session.finishTasksAndInvalidate()
        }
    }

    /// Moves a download to where it can be opened under its own name. iOS clears that place by itself.
    private static func keep(_ file: URL, as name: String?) -> URL? {
        let manager = FileManager.default
        let folder = manager.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        let safe = (name ?? "").replacingOccurrences(of: "/", with: " ").trimmingCharacters(in: CharacterSet(charactersIn: ". "))
        let kept = folder.appendingPathComponent(safe.isEmpty ? "Harbour file" : safe)
        do {
            try manager.createDirectory(at: folder, withIntermediateDirectories: true)
            try manager.moveItem(at: file, to: kept)
            return kept
        } catch {
            return nil
        }
    }

    private func share(_ file: URL) {
        let sheet = UIActivityViewController(activityItems: [file], applicationActivities: nil)
        // On an iPad it points at something, and without that it crashes.
        setCenteredPopover(sheet)
        bridge?.viewController?.present(sheet, animated: true)
    }

    private func show(_ file: URL) {
        shown = file
        let preview = QLPreviewController()
        preview.dataSource = self
        bridge?.viewController?.present(preview, animated: true)
    }

    private func failed() {
        let alert = UIAlertController(title: "Couldn’t get the file", message: "Check that you’re online, then try again.", preferredStyle: .alert)
        alert.addAction(UIAlertAction(title: "OK", style: .default))
        bridge?.viewController?.present(alert, animated: true)
    }

    func numberOfPreviewItems(in controller: QLPreviewController) -> Int {
        shown == nil ? 0 : 1
    }

    func previewController(_ controller: QLPreviewController, previewItemAt index: Int) -> QLPreviewItem {
        (shown ?? URL(fileURLWithPath: "/")) as NSURL
    }
}
