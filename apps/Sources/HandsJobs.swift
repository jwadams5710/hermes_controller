#if HERMES_HANDS
import AppKit

enum HandsAction: String, Codable, CaseIterable, Identifiable {
    case openWebsite = "open_website"
    case fetchPage = "fetch_page"
    case openApp = "open_app"
    case runShortcut = "run_shortcut"

    var id: String { rawValue }
    var title: String {
        switch self {
        case .openWebsite: return "Open website"
        case .fetchPage: return "Save web page"
        case .openApp: return "Open app"
        case .runShortcut: return "Run shortcut"
        }
    }

    static let apps: [String: String] = [
        "Finder": "com.apple.finder", "Safari": "com.apple.Safari",
        "Google Chrome": "com.google.Chrome", "TextEdit": "com.apple.TextEdit",
        "Shortcuts": "com.apple.shortcuts", "Activity Monitor": "com.apple.ActivityMonitor",
    ]
}

struct HandsRequest: Codable, Equatable {
    let action: HandsAction
    let target: String

    func checked() throws -> HandsRequest {
        let value = target.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !value.isEmpty, value.count <= 2048,
              value.unicodeScalars.allSatisfy({ !CharacterSet.controlCharacters.contains($0) })
        else { throw HandsError.message("Enter a valid target.") }
        switch action {
        case .openWebsite, .fetchPage:
            guard let parts = URLComponents(string: value), parts.scheme?.lowercased() == "https",
                  parts.user == nil, parts.password == nil, parts.port == nil,
                  let host = parts.host?.lowercased(), host.contains("."),
                  !host.hasSuffix(".local"), !host.hasSuffix(".localhost"),
                  host.last?.isLetter == true, parts.url != nil
            else { throw HandsError.message("Enter an HTTPS address with a named host and no embedded credentials.") }
        case .openApp:
            guard HandsAction.apps[value] != nil else { throw HandsError.message("Choose an app from the supported list.") }
        case .runShortcut:
            guard value.count <= 160, !value.hasPrefix("-") else { throw HandsError.message("Enter an existing shortcut name.") }
        }
        return HandsRequest(action: action, target: value)
    }
}

enum HandsError: LocalizedError {
    case message(String)
    var errorDescription: String? { if case .message(let message) = self { return message }; return nil }
}

struct HandsJob: Codable, Identifiable {
    enum State: String, Codable { case waiting, running, completed, failed }
    var id = UUID()
    let request: HandsRequest
    var state = State.waiting
    var result = ""
}

private final class HandsFetchDelegate: NSObject, URLSessionTaskDelegate, @unchecked Sendable {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

@MainActor
final class HandsStore: ObservableObject {
    static let shared = HandsStore()
    @Published private(set) var jobs: [HandsJob] = []
    @Published private(set) var busy = false
    @Published var error: String?
    private var task: Task<Void, Never>?
    private var shortcut: Process?
    let home: URL
    private var queue: URL { home.appendingPathComponent("queue.json") }

    init(home: URL = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".hermes/hands-control", isDirectory: true)) {
        self.home = home
    }

    func restore() {
        guard FileManager.default.fileExists(atPath: queue.path) else { return }
        do {
            jobs = try JSONDecoder().decode([HandsJob].self, from: Data(contentsOf: queue))
            for i in jobs.indices where jobs[i].state == .running {
                jobs[i].state = .failed
                jobs[i].result = "Interrupted. Check the target before retrying."
            }
            try persist()
        } catch { self.error = error.localizedDescription }
    }

    private func persist() throws {
        try FileManager.default.createDirectory(at: home, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        try JSONEncoder().encode(jobs).write(to: queue, options: .atomic)
    }

    func enqueue(_ requests: [HandsRequest]) {
        do {
            guard !requests.isEmpty, requests.count <= 30, jobs.count + requests.count <= 100
            else { throw HandsError.message("Queue up to 30 actions at a time and 100 total.") }
            let checked = try requests.map { try $0.checked() }
            let old = jobs
            jobs.append(contentsOf: checked.map { HandsJob(request: $0) })
            do { try persist() } catch { jobs = old; throw error }
        } catch { self.error = error.localizedDescription }
    }

    func importRequests(_ url: URL) {
        do {
            let allowed = url.startAccessingSecurityScopedResource()
            defer { if allowed { url.stopAccessingSecurityScopedResource() } }
            guard let size = try url.resourceValues(forKeys: [.fileSizeKey]).fileSize, size <= 128_000
            else { throw HandsError.message("Choose a job file smaller than 128 KB.") }
            enqueue(try JSONDecoder().decode([HandsRequest].self, from: Data(contentsOf: url)))
        } catch { self.error = error.localizedDescription }
    }

    func remove(_ id: UUID) {
        guard !busy else { return }
        let old = jobs
        jobs.removeAll { $0.id == id }
        do { try persist() } catch { jobs = old; self.error = error.localizedDescription }
    }

    func run(_ id: UUID) {
        guard !busy, let index = jobs.firstIndex(where: { $0.id == id }), jobs[index].state == .waiting else { return }
        let request = jobs[index].request
        jobs[index].state = .running
        do { try persist() } catch {
            jobs[index].state = .waiting
            self.error = error.localizedDescription
            return
        }
        busy = true
        task = Task {
            do {
                let result = try await execute(request, id: id)
                jobs[index].state = .completed
                jobs[index].result = result
            } catch {
                jobs[index].state = .failed
                jobs[index].result = error.localizedDescription
            }
            busy = false
            task = nil
            do { try persist() } catch { self.error = error.localizedDescription }
        }
    }

    func stop() {
        task?.cancel()
        if let shortcut, shortcut.isRunning { shortcut.terminate() }
    }

    private func execute(_ raw: HandsRequest, id: UUID) async throws -> String {
        let request = try raw.checked()
        switch request.action {
        case .openWebsite:
            guard NSWorkspace.shared.open(URL(string: request.target)!) else { throw HandsError.message("The default browser could not open the address.") }
            return "Sent to the default browser."
        case .openApp:
            guard let identifier = HandsAction.apps[request.target],
                  let url = NSWorkspace.shared.urlForApplication(withBundleIdentifier: identifier)
            else { throw HandsError.message("This app is unavailable.") }
            _ = try await NSWorkspace.shared.openApplication(at: url, configuration: .init())
            return "Opened " + request.target + "."
        case .fetchPage:
            let configuration = URLSessionConfiguration.ephemeral
            configuration.timeoutIntervalForRequest = 15
            configuration.timeoutIntervalForResource = 30
            configuration.httpCookieStorage = nil
            configuration.urlCredentialStorage = nil
            let session = URLSession(configuration: configuration, delegate: HandsFetchDelegate(), delegateQueue: nil)
            defer { session.invalidateAndCancel() }
            let (bytes, response) = try await session.bytes(from: URL(string: request.target)!)
            guard let http = response as? HTTPURLResponse, (200..<300).contains(http.statusCode),
                  let type = http.mimeType, type.hasPrefix("text/") || type == "application/json" else {
                throw HandsError.message("The page did not return a successful text response. Review the address or open it in a browser.")
            }
            let cap = 512 * 1024
            var body = Data()
            for try await byte in bytes {
                try Task.checkCancellation()
                guard body.count < cap else { throw HandsError.message("The response exceeded 512 KiB.") }
                body.append(byte)
            }
            let output = home.appendingPathComponent("Results", isDirectory: true)
            try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
            let path = output.appendingPathComponent(id.uuidString + ".txt")
            try body.write(to: path, options: .atomic)
            return "Saved \(body.count) bytes to Results / \(path.lastPathComponent)."
        case .runShortcut:
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/bin/shortcuts")
            process.arguments = ["run", request.target]
            process.standardOutput = FileHandle.nullDevice
            process.standardError = FileHandle.nullDevice
            shortcut = process
            defer { shortcut = nil }
            let status: Int32 = try await withCheckedThrowingContinuation { completion in
                process.terminationHandler = { completion.resume(returning: $0.terminationStatus) }
                do { try process.run() } catch { completion.resume(throwing: error) }
            }
            try Task.checkCancellation()
            guard status == 0 else { throw HandsError.message("Shortcuts returned exit status \(status). Check the shortcut and its permissions.") }
            return "Shortcut completed."
        }
    }
}
#endif
