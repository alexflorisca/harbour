import Foundation
import WebKit

/// Talks to the server outside the web view (Dock drops, the Services menu), signed in with the web view's cookie.
enum Uploader {
    struct Failure: LocalizedError {
        let message: String
        var errorDescription: String? { message }
    }

    @MainActor
    fileprivate static func authorise(_ request: inout URLRequest, for server: URL) async {
        let cookies = await WKWebsiteDataStore.default().httpCookieStore.allCookies().filter { cookie in
            let domain = cookie.domain.hasPrefix(".") ? String(cookie.domain.dropFirst()) : cookie.domain
            return server.host == domain || server.host?.hasSuffix("." + domain) == true
        }
        for (header, value) in HTTPCookie.requestHeaderFields(with: cookies) {
            request.setValue(value, forHTTPHeaderField: header)
        }
    }

    fileprivate static func check(_ response: URLResponse) throws {
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        if status == 401 { throw Failure(message: "Sign in to Harbour first.") }
        guard (200..<300).contains(status) else { throw Failure(message: "The server said \(status).") }
    }

    /// POSTs JSON and returns the decoded reply.
    @MainActor
    static func post(_ path: String, _ body: [String: Any], to server: URL) async throws -> [String: Any] {
        var request = URLRequest(url: server.appendingPathComponent(path))
        request.httpMethod = "POST"
        request.setValue("application/json", forHTTPHeaderField: "Content-Type")
        request.httpBody = try JSONSerialization.data(withJSONObject: body)
        await authorise(&request, for: server)
        let (data, response) = try await URLSession.shared.data(for: request)
        try check(response)
        return (try JSONSerialization.jsonObject(with: data) as? [String: Any]) ?? [:]
    }

    @MainActor
    static func upload(_ files: [URL], to server: URL) async throws -> [String] {
        let boundary = "recall-\(UUID().uuidString)"
        var body = Data()
        for file in files {
            let data = try Data(contentsOf: file)
            let name = file.lastPathComponent.replacingOccurrences(of: "\"", with: "'")
            body.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"files\"; filename=\"\(name)\"\r\n")
            body.append("Content-Type: application/octet-stream\r\n\r\n")
            body.append(data)
            body.append("\r\n")
        }
        body.append("--\(boundary)--\r\n")

        var request = URLRequest(url: server.appendingPathComponent("api/upload"))
        request.httpMethod = "POST"
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        await authorise(&request, for: server)
        let (data, response) = try await URLSession.shared.upload(for: request, from: body)
        try check(response)
        let json = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        return json?["ids"] as? [String] ?? []
    }
}

extension Uploader {
    /// Uploads one file as a form field, such as the call's sound for a meeting.
    @MainActor
    static func send(_ file: URL, field: String, to path: String, on server: URL) async throws {
        let boundary = "recall-\(UUID().uuidString)"
        var body = Data()
        let name = file.lastPathComponent.replacingOccurrences(of: "\"", with: "'")
        body.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"\(field)\"; filename=\"\(name)\"\r\n")
        body.append("Content-Type: audio/mp4\r\n\r\n")
        body.append(try Data(contentsOf: file))
        body.append("\r\n--\(boundary)--\r\n")
        var request = URLRequest(url: server.appendingPathComponent(path))
        request.httpMethod = "POST"
        request.timeoutInterval = 600
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        await authorise(&request, for: server)
        let (_, response) = try await URLSession.shared.upload(for: request, from: body)
        try check(response)
    }
}

private extension Data {
    mutating func append(_ string: String) {
        append(Data(string.utf8))
    }
}
