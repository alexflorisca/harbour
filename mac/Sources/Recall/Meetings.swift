import AppKit
import AVFoundation
import ScreenCaptureKit
@preconcurrency import UserNotifications

/// Meetings in the Mac app: a notification a minute before each one offering to transcribe it, starting
/// the ones planned to be transcribed, and recording
/// the call's sound, which the web view can't. The page sends the meetings to notify about and asks for the call's
/// sound; answers go back to it as `harbour:` events.
@MainActor
final class Meetings: NSObject, UNUserNotificationCenterDelegate {
    static let category = "harbour.meeting"
    static let plannedCategory = "harbour.meeting.planned"
    nonisolated private static let prefix = "meeting:"
    /// How long before a meeting the notification comes.
    private static let lead: TimeInterval = 60

    private let server: () -> URL
    private let page: () -> Browser
    private let show: () -> Void
    private let bringUp: () -> Void
    /// What starts each planned meeting, and the ones started since the app opened.
    private var starts: [DispatchWorkItem] = []
    private var started: Set<String> = []
    /// Held while a meeting is planned, so macOS doesn't put the app to sleep behind other windows.
    private var awake: NSObjectProtocol?
    private var checks: Timer?
    /// How often the page is asked to look for meetings added, planned or moved elsewhere.
    private static let every: TimeInterval = 10 * 60
    private var capture: CallCapture?
    private var asked = false

    init(server: @escaping () -> URL, page: @escaping () -> Browser, show: @escaping () -> Void,
         bringUp: @escaping () -> Void) {
        self.server = server
        self.page = page
        self.show = show
        self.bringUp = bringUp
        super.init()
        // A page that can't be seen has its own timers stopped, so it's reminded from here.
        checks = Timer.scheduledTimer(withTimeInterval: Self.every, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.tell("harbour:check-meetings", "") }
        }
        let center = UNUserNotificationCenter.current()
        center.delegate = self
        let transcribe = UNNotificationAction(identifier: "transcribe", title: "Transcribe", options: [.foreground])
        let later = UNNotificationAction(identifier: "later", title: "Not now", options: [])
        let unplan = UNNotificationAction(identifier: "unplan", title: "Don't transcribe", options: [])
        center.setNotificationCategories([
            UNNotificationCategory(identifier: Self.category, actions: [transcribe, later], intentIdentifiers: [], options: []),
            UNNotificationCategory(identifier: Self.plannedCategory, actions: [unplan], intentIdentifiers: [], options: []),
        ])
    }

    func handle(_ body: [String: Any]) {
        switch body["type"] as? String {
        case "meetings":
            let meetings = body["meetings"] as? [[String: Any]] ?? []
            schedule(meetings)
            plan(meetings)
        case "callStart":
            if let item = body["item"] as? String { startCall(item) }
        case "callStop":
            if let item = body["item"] as? String { stopCall(item, keep: body["keep"] as? Bool ?? false) }
        default:
            break
        }
    }

    private func tell(_ event: String, _ detail: Any) {
        guard let data = try? JSONSerialization.data(withJSONObject: detail, options: [.fragmentsAllowed]),
              let json = String(data: data, encoding: .utf8) else { return }
        page().webView.evaluateJavaScript("window.dispatchEvent(new CustomEvent('\(event)', {detail: \(json)}))")
    }

    // MARK: Notifications

    /// Replaces the scheduled meeting notifications with one for each meeting still more than a minute away.
    private func schedule(_ meetings: [[String: Any]]) {
        let center = UNUserNotificationCenter.current()
        let iso = ISO8601DateFormatter()
        let time = DateFormatter()
        time.timeStyle = .short
        time.dateStyle = .none
        var requests: [UNNotificationRequest] = []
        for m in meetings.prefix(40) {
            guard let key = m["key"] as? String, let title = m["title"] as? String, let start = m["start"] as? String,
                  let at = iso.date(from: start) ?? Self.fractional(start) else { continue }
            let fire = at.addingTimeInterval(-Self.lead)
            guard fire > Date() else { continue }
            let content = UNMutableNotificationContent()
            content.title = title
            let people = (m["attendees"] as? [String] ?? []).prefix(4).joined(separator: ", ")
            let planned = m["planned"] as? Bool ?? false
            content.body = "Starts at \(time.string(from: at))\(people.isEmpty ? "" : " with \(people)"). "
                + (planned ? "Keep Harbour open to transcribe it." : "Transcribe it?")
            content.sound = .default
            content.categoryIdentifier = planned ? Self.plannedCategory : Self.category
            content.userInfo = ["key": key]
            let trigger = UNTimeIntervalNotificationTrigger(timeInterval: fire.timeIntervalSinceNow, repeats: false)
            requests.append(UNNotificationRequest(identifier: Self.prefix + key, content: content, trigger: trigger))
        }
        center.getPendingNotificationRequests { pending in
            let old = pending.map(\.identifier).filter { $0.hasPrefix(Self.prefix) }
            center.removePendingNotificationRequests(withIdentifiers: old)
            guard !requests.isEmpty else { return }
            center.requestAuthorization(options: [.alert, .sound]) { granted, _ in
                guard granted else { return }
                requests.forEach { center.add($0) }
            }
        }
    }

    /// Has the page start recording each planned meeting when it starts, or at once when it already has: the Mac may have
    /// been asleep, or the app closed. The page checks first that the meeting hasn't been moved or called off.
    private func plan(_ meetings: [[String: Any]]) {
        starts.forEach { $0.cancel() }
        starts = []
        let iso = ISO8601DateFormatter()
        for m in meetings where m["planned"] as? Bool ?? false {
            guard let key = m["key"] as? String, !started.contains(key),
                  let from = m["start"] as? String, let start = iso.date(from: from) ?? Self.fractional(from),
                  let to = m["end"] as? String, let end = iso.date(from: to) ?? Self.fractional(to), end > Date() else { continue }
            let work = DispatchWorkItem { [weak self] in
                MainActor.assumeIsolated {
                    guard let self, end > Date() else { return }
                    self.started.insert(key)
                    // A web view that can't be seen may not be given the microphone.
                    self.bringUp()
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1) { self.tell("harbour:begin-meeting", key) }
                }
            }
            starts.append(work)
            // By the clock on the wall, which goes on while the Mac is asleep.
            DispatchQueue.main.asyncAfter(wallDeadline: .now() + max(0, start.timeIntervalSinceNow), execute: work)
        }
        if let awake, starts.isEmpty {
            ProcessInfo.processInfo.endActivity(awake)
            self.awake = nil
        } else if awake == nil, !starts.isEmpty {
            awake = ProcessInfo.processInfo.beginActivity(options: .userInitiatedAllowingIdleSystemSleep, reason: "A meeting is planned to be transcribed")
        }
    }

    private static func fractional(_ s: String) -> Date? {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.date(from: s)
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                            withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound])
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                            withCompletionHandler completionHandler: @escaping () -> Void) {
        let key = response.notification.request.content.userInfo["key"] as? String
        let action = response.actionIdentifier
        Task { @MainActor in
            if let key {
                if action == "unplan" {
                    self.tell("harbour:unplan-meeting", key)
                } else if action == "later" {
                    self.tell("harbour:dismiss-meeting", key)
                } else if action != UNNotificationDismissActionIdentifier {
                    self.show()
                    self.tell(action == "transcribe" ? "harbour:transcribe-meeting" : "harbour:open-meeting", key)
                }
            }
            completionHandler()
        }
    }

    // MARK: The call's sound

    private func startCall(_ item: String) {
        if capture != nil { _ = stopCall(nil, keep: false) }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent("Harbour call \(UUID().uuidString).m4a")
        let call = CallCapture(file: file)
        capture = call
        Task {
            do {
                try await call.start()
                tell("harbour:call", ["state": "started", "item": item])
            } catch {
                capture = nil
                tell("harbour:call", ["state": "error", "item": item, "message": Self.explain(error)])
            }
        }
    }

    @discardableResult
    private func stopCall(_ item: String?, keep: Bool) -> Bool {
        guard let call = capture else {
            if let item { tell("harbour:call", ["state": "error", "item": item, "message": "The call's sound wasn't being recorded."]) }
            return false
        }
        capture = nil
        Task {
            let file = await call.stop()
            guard keep, let item else {
                if let file { try? FileManager.default.removeItem(at: file) }
                return
            }
            guard let file, let started = call.startedAt else {
                tell("harbour:call", ["state": "error", "item": item, "message": "No sound came from the call."])
                return
            }
            do {
                try await Uploader.send(file, field: "file", to: "api/meetings/\(item)/call", on: server())
                try? FileManager.default.removeItem(at: file)
                tell("harbour:call", ["state": "uploaded", "item": item, "startedAt": started.timeIntervalSince1970 * 1000])
            } catch {
                // There is no other copy of it.
                let kept = Self.keepInDownloads(file) ? " The call's sound was kept in Downloads." : ""
                tell("harbour:call", ["state": "error", "item": item, "message": error.localizedDescription + kept])
            }
        }
        return true
    }

    private static func keepInDownloads(_ file: URL) -> Bool {
        let folder = FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask)[0]
        return (try? FileManager.default.moveItem(at: file, to: folder.appendingPathComponent(file.lastPathComponent))) != nil
    }

    private static func explain(_ error: Error) -> String {
        let e = error as NSError
        // ScreenCaptureKit refuses until Harbour is allowed to record the screen and system audio.
        if e.domain == SCStreamErrorDomain || e.code == -3801 {
            return "Allow Harbour in System Settings → Privacy & Security → Screen & System Audio Recording, then quit and reopen Harbour."
        }
        return error.localizedDescription
    }
}

/// The sound every other app on the Mac plays (the call), written to an AAC file as it comes.
final class CallCapture: NSObject, SCStreamOutput, SCStreamDelegate, @unchecked Sendable {
    let file: URL
    private var stream: SCStream?
    private var writer: AVAssetWriter?
    private var input: AVAssetWriterInput?
    private let queue = DispatchQueue(label: "app.recall.call-audio")
    /// When the first sound arrived, to line the call up with the microphone recorded in the page.
    private(set) var startedAt: Date?

    init(file: URL) {
        self.file = file
    }

    func start() async throws {
        let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
        guard let display = content.displays.first else {
            throw NSError(domain: "Harbour", code: 1, userInfo: [NSLocalizedDescriptionKey: "No display to record the sound from."])
        }
        let filter = SCContentFilter(display: display, excludingApplications: [], exceptingWindows: [])
        let config = SCStreamConfiguration()
        config.capturesAudio = true
        config.excludesCurrentProcessAudio = true
        config.sampleRate = 48000
        config.channelCount = 2
        // Only the sound is kept; the picture is as small and rare as ScreenCaptureKit allows.
        config.width = 2
        config.height = 2
        config.minimumFrameInterval = CMTime(value: 1, timescale: 1)

        let writer = try AVAssetWriter(outputURL: file, fileType: .m4a)
        let input = AVAssetWriterInput(mediaType: .audio, outputSettings: [
            AVFormatIDKey: kAudioFormatMPEG4AAC,
            AVSampleRateKey: 48000,
            AVNumberOfChannelsKey: 2,
            AVEncoderBitRateKey: 96000,
        ])
        input.expectsMediaDataInRealTime = true
        writer.add(input)
        self.writer = writer
        self.input = input

        let stream = SCStream(filter: filter, configuration: config, delegate: self)
        try stream.addStreamOutput(self, type: .audio, sampleHandlerQueue: queue)
        try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: queue)
        try await stream.startCapture()
        self.stream = stream
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer buffer: CMSampleBuffer, of type: SCStreamOutputType) {
        guard type == .audio, buffer.isValid, let writer, let input else { return }
        if startedAt == nil {
            guard writer.startWriting() else { return }
            writer.startSession(atSourceTime: buffer.presentationTimeStamp)
            startedAt = Date()
        }
        if writer.status == .writing, input.isReadyForMoreMediaData {
            input.append(buffer)
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) {
        NSLog("Harbour: the call's sound stopped: \(error.localizedDescription)")
    }

    /// Stops and finishes the file. Nil when no sound ever came.
    func stop() async -> URL? {
        if let stream { try? await stream.stopCapture() }
        stream = nil
        let (writer, began): (AVAssetWriter?, Bool) = queue.sync { (self.writer, self.startedAt != nil) }
        guard let writer, began else { return nil }
        queue.sync { input?.markAsFinished() }
        await writer.finishWriting()
        return writer.status == .completed ? file : nil
    }
}
