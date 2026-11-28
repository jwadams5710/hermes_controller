import AppKit
import SwiftUI
import UserNotifications
import CryptoKit
import Darwin

@MainActor
final class MacMemoryNotifications: NSObject, ObservableObject, UNUserNotificationCenterDelegate {
    static let shared = MacMemoryNotifications()
    @Published private(set) var permissionText = "Checking notification permission…"
    @Published private(set) var authorized = false
    @Published private(set) var denied = false
    @Published private(set) var lastError: String?
    private let center = UNUserNotificationCenter.current()
    private var home: URL?
    private var guardRecord: URL?
    private var startedAt = Date()
    private var timer: Timer?
    private var polling = false
    private var sending = false
    private var ticks = 0
    private var handled = Set<String>()
    private var requestPending = false
    private var testMode = false

    func start(home: URL) {
        guard self.home == nil else { return }
        self.home = home; startedAt = Date()
        testMode = ProcessInfo.processInfo.arguments.contains("--ui-smoke-test")
        var runtime = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".hermes/incubator-runtime")
        if let resource = Bundle.main.resourceURL,
           let data = try? Data(contentsOf: resource.appendingPathComponent("config.json")),
           let config = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
           let path = config["runtime"] as? String { runtime = URL(fileURLWithPath: path) }
        guardRecord = runtime.appendingPathComponent("guard-stop.json")
        center.delegate = self
        if !testMode { refreshPermission(askIfNeeded: true) }
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self = self else { return }
                self.ticks += 1
                if self.ticks % 12 == 0 && !self.testMode { self.refreshPermission() }
                self.poll()
            }
        }
    }

    func refreshPermission(askIfNeeded: Bool = false) {
        guard !testMode else { permissionText = "Notifications are suppressed in UI tests."; return }
        center.getNotificationSettings { settings in
            DispatchQueue.main.async {
                self.authorized = settings.authorizationStatus == .authorized || settings.authorizationStatus == .provisional
                self.denied = settings.authorizationStatus == .denied
                self.permissionText = self.authorized ? "Memory, workflow, and pitch alerts are enabled." : (self.denied ? "Notifications are off in macOS." : "Allow notifications to receive Hermes alerts.")
                if askIfNeeded && settings.authorizationStatus == .notDetermined { self.requestPermission() }
            }
        }
    }

    func requestPermission() {
        guard !testMode, !requestPending else { return }
        requestPending = true
        center.requestAuthorization(options: [.alert, .sound]) { _, error in
            DispatchQueue.main.async {
                self.requestPending = false
                self.lastError = error?.localizedDescription
                self.refreshPermission()
            }
        }
    }

    private func poll() {
        guard authorized, !testMode, !polling, !sending, let source = guardRecord, let home = home else { return }
        polling = true
        let start = startedAt
        DispatchQueue.global(qos: .utility).async {
            let records = [Self.read(source), Self.read(source.deletingLastPathComponent().appendingPathComponent("memory-freeze.json"))]
            let delivered = Self.read(home.appendingPathComponent("notification-state.json"))["id"] as? String
            let incidents = records.compactMap { MemoryNotificationIncident.eligible(record: $0, startedAt: start, lastDelivered: delivered) }.sorted { $0.id < $1.id }
            DispatchQueue.main.async {
                self.polling = false
                if let incident = incidents.first(where: { !self.handled.contains($0.id) }) { self.deliver(incident, home: home) }
            }
        }
    }

    nonisolated private static func read(_ url: URL) -> [String: Any] {
        guard let size = try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize, size < 16384,
              let data = try? Data(contentsOf: url), let value = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
        return value
    }

    func notifyWorkflow(_ issue: WorkflowIssue) {
        guard authorized, !testMode, !sending, let home, !handled.contains(issue.id) else { return }
        let incident = MemoryNotificationIncident(id: issue.id, title: "Hermes workflow needs attention",
            body: String(issue.message.prefix(220)) + " Open Hermes Control to review.")
        deliver(incident, home: home, workflow: true)
    }

    private func deliver(_ incident: MemoryNotificationIncident, home: URL, workflow: Bool = false) {
        let receipt = home.appendingPathComponent(workflow ? "workflow-notification-state.json" : "notification-state.json")
        // A short cross-process lease prevents two open app copies alerting together.
        let fd = open(home.appendingPathComponent("notification.lock").path, O_CREAT | O_RDWR | O_CLOEXEC, 0o600)
        guard fd >= 0 else { lastError = "Could not open the notification lock."; return }
        guard flock(fd, LOCK_EX | LOCK_NB) == 0 else { close(fd); return }
        if Self.read(receipt)["id"] as? String == incident.id {
            flock(fd, LOCK_UN); close(fd); handled.insert(incident.id); return
        }
        sending = true
        let content = UNMutableNotificationContent()
        content.title = incident.title; content.body = incident.body; content.sound = .default
        if workflow { content.userInfo = ["hermesWorkflowIssue": incident.id] }
        let identifier = (workflow ? "hermes-workflow-" : "hermes-memory-") + SHA256.hash(data: Data(incident.id.utf8)).prefix(10).map { String(format: "%02x", $0) }.joined()
        center.add(UNNotificationRequest(identifier: identifier, content: content, trigger: nil)) { error in
            DispatchQueue.main.async {
                defer { flock(fd, LOCK_UN); close(fd); self.sending = false }
                // Never hammer Notification Center or repeatedly alert on an I/O error.
                self.handled.insert(incident.id)
                if let error = error { self.lastError = error.localizedDescription; return }
                do {
                    try JSONSerialization.data(withJSONObject: ["id": incident.id]).write(to: receipt, options: .atomic)
                    self.lastError = nil
                } catch { self.lastError = "Alert submitted, but its receipt could not be saved: " + error.localizedDescription }
            }
        }
    }

    func testAlert() {
        guard authorized, !testMode else { return }
        let content = UNMutableNotificationContent()
        content.title = "Hermes notification test"
        content.body = "Memory alerts are configured. This is only a test; no AI work was stopped."
        content.sound = .default
        center.add(UNNotificationRequest(identifier: "hermes-test-" + UUID().uuidString, content: content, trigger: nil)) { error in
            DispatchQueue.main.async { self.lastError = error?.localizedDescription }
        }
    }

    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification, withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound])
    }
    nonisolated func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse, withCompletionHandler completionHandler: @escaping () -> Void) {
        Task { @MainActor in
            if let id = response.notification.request.content.userInfo["hermesPitchEvent"] as? String, PitchNotifications.shared.open(eventID: id) { return }
            AppDelegate.current?.showControls()
            if response.notification.request.content.userInfo["hermesWorkflowIssue"] != nil {
                NotificationCenter.default.post(name: Notification.Name("HermesShowWorkflowIssue"), object: nil)
            }
        }
        completionHandler()
    }
}

struct MacNotificationSettings: View {
    @ObservedObject private var alerts = MacMemoryNotifications.shared
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack { Text("Mac notifications").font(.headline); SettingInfoButton(title: "Mac notifications", explanation: alerts.permissionText + " One alert per new memory freeze or automatic memory-protection stop, when a workflow stops for review, and when pitch writing starts or its saved PDF is ready. Keep Hermes Control running; its window can be closed. To enable alerts, choose Notifications → Hermes Control in System Settings."); Spacer() }
            if let error = alerts.lastError { Text(error).font(.callout).foregroundStyle(.orange) }
            HStack {
                if alerts.denied {
                    Button("Open System Settings") { NSWorkspace.shared.open(URL(fileURLWithPath: "/System/Applications/System Settings.app")) }
                } else if !alerts.authorized { Button("Allow alerts") { alerts.requestPermission() } }
                Button("Test notification") { alerts.testAlert() }.disabled(!alerts.authorized)
            }
        }.onAppear { alerts.refreshPermission() }
    }
}
