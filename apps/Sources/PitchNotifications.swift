import AppKit
import UserNotifications
import CryptoKit
import Darwin

@MainActor
final class PitchNotifications {
    static let shared = PitchNotifications()
    private var home: URL?
    private var timer: Timer?
    private var busy = false

    func start(home: URL) {
        guard self.home == nil, !ProcessInfo.processInfo.arguments.contains("--ui-smoke-test") else { return }
        self.home = home
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.poll() }
        }
    }

    private static func records(_ url: URL) -> [[String: Any]] {
        guard let size = try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize, size < 2_000_000,
              let data = try? Data(contentsOf: url), let value = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] else { return [] }
        return value
    }

    private func poll() {
        guard !busy, let home = home, MacMemoryNotifications.shared.authorized else { return }
        let fd = Darwin.open(home.appendingPathComponent("pitch-notifications.lock").path, O_CREAT | O_RDWR | O_CLOEXEC, 0o600)
        guard fd >= 0 else { return }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { close(fd); return }
        let receiptURL = home.appendingPathComponent("pitch-notification-receipts.json")
        var receipts = Self.records(receiptURL)
        let delivered = Set(receipts.compactMap { $0["id"] as? String })
        guard let event = Self.records(home.appendingPathComponent("pitch-notifications.json")).first(where: {
            guard let id = $0["id"] as? String, let phase = $0["phase"] as? String else { return false }
            return !delivered.contains(id) && ["started", "ready"].contains(phase)
        }), let id = event["id"] as? String, let phase = event["phase"] as? String else {
            flock(fd, LOCK_UN); close(fd); return
        }
        busy = true
        let content = UNMutableNotificationContent()
        let name = event["idea_title"] as? String ?? "Idea"
        content.title = phase == "ready" ? "Pitch ready — \(name)" : "Writing pitch — \(name)"
        content.body = phase == "ready" ? "Saved results are ready to review. Click to open the PDF. Owner approval is still required." : "The research has reached pitch writing. You will receive another alert once its files are saved."
        content.sound = .default
        content.userInfo = ["hermesPitchEvent": id]
        let identifier = "hermes-pitch-" + SHA256.hash(data: Data(id.utf8)).prefix(10).map { String(format: "%02x", $0) }.joined()
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: identifier, content: content, trigger: nil)) { error in
            Task { @MainActor in
                defer { flock(fd, LOCK_UN); close(fd); self.busy = false }
                if error == nil {
                    receipts.append(["id": id])
                    if let data = try? JSONSerialization.data(withJSONObject: Array(receipts.suffix(1000))) {
                        try? data.write(to: receiptURL, options: .atomic)
                    }
                }
            }
        }
    }

    func open(eventID: String) -> Bool {
        guard let home = home,
              let event = Self.records(home.appendingPathComponent("pitch-notifications.json")).first(where: { $0["id"] as? String == eventID }),
              event["phase"] as? String == "ready", let path = event["path"] as? String else { return false }
        let file = URL(fileURLWithPath: path).standardizedFileURL.resolvingSymlinksInPath()
        guard file.pathExtension.lowercased() == "pdf", file.deletingLastPathComponent().lastPathComponent == "Business Pitches",
              FileManager.default.fileExists(atPath: file.path) else { return false }
        return NSWorkspace.shared.open(file)
    }
}
