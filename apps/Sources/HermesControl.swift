import SwiftUI
import AppKit
import Foundation
import CryptoKit

private let accent = Color(red: 0.13, green: 0.43, blue: 0.39)
private let controlLogText = Color(nsColor: NSColor(name: nil) { appearance in
    appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        ? NSColor(calibratedRed: 0.46, green: 0.83, blue: 0.74, alpha: 1)
        : NSColor(calibratedRed: 0.08, green: 0.35, blue: 0.31, alpha: 1)
})

struct LogLine: Decodable, Identifiable {
    var id: String
    var time: String
    var message: String
    var kind: String
    enum CodingKeys: String, CodingKey { case id, time, message, kind }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decodeIfPresent(String.self, forKey: .id) ?? UUID().uuidString
        time = try c.decodeIfPresent(String.self, forKey: .time) ?? ""
        message = try c.decodeIfPresent(String.self, forKey: .message) ?? ""
        kind = try c.decodeIfPresent(String.self, forKey: .kind) ?? "info"
    }
    var color: Color {
        switch kind.lowercased() {
        case "error": return .red
        case "warning": return .orange
        case "control": return controlLogText
        default: return .primary
        }
    }
}

struct WorkerSnapshot: Decodable {
    var slot: Int
    var stage: String
    var activity: String
    var jobId: String?
    var logs: [LogLine]
    static func empty(_ slot: Int) -> WorkerSnapshot {
        WorkerSnapshot(slot: slot, stage: "Not assigned", activity: "Waiting for an assignment", jobId: nil, logs: [])
    }
    init(slot: Int, stage: String, activity: String, jobId: String?, logs: [LogLine]) {
        self.slot = slot; self.stage = stage; self.activity = activity; self.jobId = jobId; self.logs = logs
    }
    enum CodingKeys: String, CodingKey { case slot, stage, activity, jobId, logs }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        slot = try c.decode(Int.self, forKey: .slot)
        stage = try c.decodeIfPresent(String.self, forKey: .stage) ?? "Not assigned"
        activity = try c.decodeIfPresent(String.self, forKey: .activity) ?? ""
        jobId = try c.decodeIfPresent(String.self, forKey: .jobId)
        logs = try c.decodeIfPresent([LogLine].self, forKey: .logs) ?? []
    }
}

struct PlanChoice: Decodable, Identifiable {
    var id: String
    var title: String
    static let builtins = [PlanChoice(id: "incubator", title: "Business incubator"), PlanChoice(id: "personal", title: "Personal Idea"), PlanChoice(id: "check", title: "Connection check")]
}

struct PersonalIdeaSnapshot: Decodable, Identifiable {
    var id: String
    var title: String
    var version: Int
    var status: String
    var summary: String
    var jurisdiction: String
    var hasCheckpoint: Bool
    enum CodingKeys: String, CodingKey { case id, title, version, status, summary, jurisdiction, hasCheckpoint }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        id = try c.decode(String.self, forKey: .id)
        title = try c.decodeIfPresent(String.self, forKey: .title) ?? "Untitled idea"
        version = try c.decodeIfPresent(Int.self, forKey: .version) ?? 1
        status = try c.decodeIfPresent(String.self, forKey: .status) ?? "Saved"
        summary = try c.decodeIfPresent(String.self, forKey: .summary) ?? ""
        jurisdiction = try c.decodeIfPresent(String.self, forKey: .jurisdiction) ?? ""
        hasCheckpoint = try c.decodeIfPresent(Bool.self, forKey: .hasCheckpoint) ?? false
    }
}

struct StageSettings: Decodable {
    var version = 1
    var normalMinutes = 10
    var pitchMinutes = 30
    var webSearchesPerStage = 5
    var maxActiveWorkers = 1
    var freeRamGb = 4
    init() {}
    enum CodingKeys: String, CodingKey { case version, normalMinutes, pitchMinutes, webSearchesPerStage, maxActiveWorkers, freeRamGb }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        version = try c.decodeIfPresent(Int.self, forKey: .version) ?? 1
        normalMinutes = try c.decodeIfPresent(Int.self, forKey: .normalMinutes) ?? 10
        pitchMinutes = try c.decodeIfPresent(Int.self, forKey: .pitchMinutes) ?? 30
        webSearchesPerStage = try c.decodeIfPresent(Int.self, forKey: .webSearchesPerStage) ?? 5
        maxActiveWorkers = try c.decodeIfPresent(Int.self, forKey: .maxActiveWorkers) ?? 1
        freeRamGb = try c.decodeIfPresent(Int.self, forKey: .freeRamGb) ?? 4
    }
}

struct WorkflowIssue: Decodable {
    let id: String
    let message: String
    let canContinue: Bool
}

struct ControlSnapshot: Decodable {
    var status: String
    var detail: String
    var updatedAt: String
    var plan: String
    var planTitle: String
    var project: String
    var modelGb: Double
    var headroomGb: Double
    var workers: [WorkerSnapshot]
    var backendPid: Int
    var active: Bool
    var safeToClose: Bool
    var plans: [PlanChoice] = PlanChoice.builtins
    var planErrors: [String] = []
    var settings = StageSettings()
    var settingsError = ""
    var settingsRequestId = ""
    var personalIdeas: [PersonalIdeaSnapshot] = []
    var personalIdeaId = ""
    var personalRequestId = ""
    var personalError = ""
    var planner = PlannerSnapshot()
    var workflowIssue: WorkflowIssue?
    static var stopped: ControlSnapshot {
        ControlSnapshot(status: "Stopped", detail: "Reading saved state. No new work starts until you choose Start.",
                        updatedAt: "", plan: "incubator", planTitle: "Business incubator", project: "",
                        modelGb: 0, headroomGb: 0, workers: [.empty(0), .empty(1)],
                        backendPid: 0, active: false, safeToClose: true)
    }
    init(status: String, detail: String, updatedAt: String, plan: String, planTitle: String, project: String,
         modelGb: Double, headroomGb: Double, workers: [WorkerSnapshot], backendPid: Int, active: Bool, safeToClose: Bool) {
        self.status = status; self.detail = detail; self.updatedAt = updatedAt; self.plan = plan
        self.planTitle = planTitle; self.project = project; self.modelGb = modelGb; self.headroomGb = headroomGb
        self.workers = workers; self.backendPid = backendPid; self.active = active; self.safeToClose = safeToClose
    }
    enum CodingKeys: String, CodingKey {
        case status, detail, updatedAt, plan, planTitle, project, modelGb, headroomGb, workers, backendPid, active, safeToClose, plans, planErrors, settings, settingsError, settingsRequestId, personalIdeas, personalIdeaId, personalRequestId, personalError, planner, workflowIssue
    }
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        status = try c.decodeIfPresent(String.self, forKey: .status) ?? "Stopped"
        detail = try c.decodeIfPresent(String.self, forKey: .detail) ?? ""
        updatedAt = try c.decodeIfPresent(String.self, forKey: .updatedAt) ?? ""
        plan = try c.decodeIfPresent(String.self, forKey: .plan) ?? "incubator"
        planTitle = try c.decodeIfPresent(String.self, forKey: .planTitle) ?? "Business incubator"
        project = try c.decodeIfPresent(String.self, forKey: .project) ?? ""
        modelGb = try c.decodeIfPresent(Double.self, forKey: .modelGb) ?? 0
        headroomGb = try c.decodeIfPresent(Double.self, forKey: .headroomGb) ?? 0
        workers = try c.decodeIfPresent([WorkerSnapshot].self, forKey: .workers) ?? []
        backendPid = try c.decodeIfPresent(Int.self, forKey: .backendPid) ?? 0
        active = try c.decodeIfPresent(Bool.self, forKey: .active) ?? false
        safeToClose = try c.decodeIfPresent(Bool.self, forKey: .safeToClose) ?? false
        plans = try c.decodeIfPresent([PlanChoice].self, forKey: .plans) ?? PlanChoice.builtins
        planErrors = try c.decodeIfPresent([String].self, forKey: .planErrors) ?? []
        settings = try c.decodeIfPresent(StageSettings.self, forKey: .settings) ?? StageSettings()
        settingsError = try c.decodeIfPresent(String.self, forKey: .settingsError) ?? ""
        settingsRequestId = try c.decodeIfPresent(String.self, forKey: .settingsRequestId) ?? ""
        personalIdeas = try c.decodeIfPresent([PersonalIdeaSnapshot].self, forKey: .personalIdeas) ?? []
        personalIdeaId = try c.decodeIfPresent(String.self, forKey: .personalIdeaId) ?? ""
        personalRequestId = try c.decodeIfPresent(String.self, forKey: .personalRequestId) ?? ""
        personalError = try c.decodeIfPresent(String.self, forKey: .personalError) ?? ""
        planner = try c.decodeIfPresent(PlannerSnapshot.self, forKey: .planner) ?? PlannerSnapshot()
        workflowIssue = try c.decodeIfPresent(WorkflowIssue.self, forKey: .workflowIssue)
    }
    func worker(_ slot: Int) -> WorkerSnapshot { workers.first { $0.slot == slot } ?? .empty(slot) }
}

enum LocalError: LocalizedError {
    case message(String)
    var errorDescription: String? { if case .message(let text) = self { return text }; return nil }
}

@MainActor
final class ControlStore: ObservableObject {
    static let shared = ControlStore()
    @Published var state = ControlSnapshot.stopped
    @Published var selectedPlan = "incubator"
    @Published var localError: String?
    @Published var plannerHasUnsavedChanges = false
    @Published var showHelp = false
    @Published var showSettings = false
    @Published var settingsSaveError: String?
    @Published var didReadSnapshot = false
    @Published var snapshotAge: TimeInterval = 0
    @Published var pendingAction: String?
    let home: URL = {
        let args = ProcessInfo.processInfo.arguments
        if let i = args.firstIndex(of: "--control-home"), i + 1 < args.count {
            return URL(fileURLWithPath: args[i + 1], isDirectory: true)
        }
        return FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".hermes/control-center", isDirectory: true)
    }()
    private var didStart = false
    private var timer: Timer?
    private var isReading = false
    private var pendingURL: URL?
    private var launchedProcess: Process?
    private var backendDirectory: URL?
    private var config: [String: Any] = [:]
    var quitWhenSafe = false

    var lowerStatus: String { state.status.lowercased() }
    var transitional: Bool { ["starting", "pausing", "resuming", "shutting down"].contains(lowerStatus) }
    var stale: Bool { didReadSnapshot && snapshotAge > (transitional ? 65 : 20) }
    var shouldWarnOnClose: Bool { !didReadSnapshot || stale || pendingAction != nil || state.active || transitional || !state.safeToClose }
    var canChoosePlan: Bool {
        let selectable = ["stopped", "safe to close", "plan complete"].contains(lowerStatus) ||
            (lowerStatus == "needs attention" && state.project.isEmpty)
        return !state.active && pendingAction == nil && selectable
    }
    var canEditPersonal: Bool {
        didReadSnapshot && !stale && localError == nil && !state.active && pendingAction == nil && !transitional && lowerStatus != "recovery needed"
    }
    var canStart: Bool { didReadSnapshot && !stale && localError == nil && canChoosePlan }
    var canPause: Bool {
        didReadSnapshot && !stale && pendingAction == nil && ["running", "resuming", "cooling off"].contains(lowerStatus)
    }
    var canContinue: Bool {
        didReadSnapshot && !stale && pendingAction == nil && !state.project.isEmpty &&
        ["paused", "needs attention", "safe to close", "stopped"].contains(lowerStatus)
    }
    var canShutdown: Bool {
        didReadSnapshot && pendingAction == nil && lowerStatus != "shutting down" &&
            (!state.safeToClose || ["needs attention", "recovery needed"].contains(lowerStatus))
    }
    var statusColor: Color {
        if stale || localError != nil { return .orange }
        switch lowerStatus {
        case "running", "cooling off": return accent
        case "starting", "pausing", "resuming", "shutting down": return .orange
        case "needs attention", "recovery needed": return .red
        case "safe to close", "plan complete": return accent
        default: return .secondary
        }
    }

    func start() {
        guard !didStart else { return }
        didStart = true
        do {
            try FileManager.default.createDirectory(at: home.appendingPathComponent("commands"),
                withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            if let birth = EmergencyStop.birth(ProcessInfo.processInfo.processIdentifier) {
                let identity: [String: Any] = ["pid": ProcessInfo.processInfo.processIdentifier, "birth": birth]
                try JSONSerialization.data(withJSONObject: identity).write(to: home.appendingPathComponent("client.json"), options: .atomic)
            }
            try installBackend()
            try launchBackend()
        } catch { localError = error.localizedDescription }
        MacMemoryNotifications.shared.start(home: home)
        PitchNotifications.shared.start(home: home)
        refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.refresh() }
        }
    }

    private func installBackend() throws {
        guard let resources = Bundle.main.resourceURL else { throw LocalError.message("The app resources are missing.") }
        let source = resources.appendingPathComponent("backend", isDirectory: true)
        let configuration = resources.appendingPathComponent("config.json")
        let data = try Data(contentsOf: configuration)
        config = (try JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:]
        let files = try FileManager.default.contentsOfDirectory(at: source, includingPropertiesForKeys: nil)
            .filter { $0.pathExtension == "py" }.sorted { $0.lastPathComponent < $1.lastPathComponent }
        guard files.contains(where: { $0.lastPathComponent == "supervisor.py" }) else {
            throw LocalError.message("The local controller is missing from this app.")
        }
        var hash = SHA256(); hash.update(data: data)
        for file in files {
            hash.update(data: Data(file.lastPathComponent.utf8)); hash.update(data: try Data(contentsOf: file))
        }
        let digest = hash.finalize().prefix(6).map { String(format: "%02x", $0) }.joined()
        let rawVersion = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "1"
        let version = rawVersion.filter { $0.isLetter || $0.isNumber || ".-_".contains($0) }
        let destination = home.appendingPathComponent("backend-\(version)-\(digest)", isDirectory: true)
        if !FileManager.default.fileExists(atPath: destination.path) {
            let staging = home.appendingPathComponent(".install-\(UUID().uuidString)", isDirectory: true)
            try FileManager.default.createDirectory(at: staging, withIntermediateDirectories: false,
                                                   attributes: [.posixPermissions: 0o700])
            defer { try? FileManager.default.removeItem(at: staging) }
            for file in files { try FileManager.default.copyItem(at: file, to: staging.appendingPathComponent(file.lastPathComponent)) }
            try data.write(to: staging.appendingPathComponent("config.json"), options: .atomic)
            do { try FileManager.default.moveItem(at: staging, to: destination) }
            catch {
                if !FileManager.default.fileExists(atPath: destination.path) { throw error }
            }
        }
        backendDirectory = destination
    }

    private func launchBackend() throws {
        guard let directory = backendDirectory else { throw LocalError.message("The local controller is unavailable.") }
        let python = URL(fileURLWithPath: "/opt/homebrew/bin/python3")
        guard FileManager.default.isExecutableFile(atPath: python.path) else {
            throw LocalError.message("The installed Python runtime is unavailable. Open the local log for details.")
        }
        let log = home.appendingPathComponent("supervisor.log")
        if !FileManager.default.fileExists(atPath: log.path) { FileManager.default.createFile(atPath: log.path, contents: nil) }
        let handle = try FileHandle(forWritingTo: log); try handle.seekToEnd()
        let process = Process()
        process.executableURL = python
        process.arguments = [directory.appendingPathComponent("supervisor.py").path, "--config", directory.appendingPathComponent("config.json").path, "--home", home.path]
        process.currentDirectoryURL = directory
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONUNBUFFERED"] = "1"
        process.environment = environment
        process.standardOutput = handle; process.standardError = handle
        try process.run()
        launchedProcess = process
        // The supervisor has its own lifetime flock; a second app simply reconnects.
    }

    func reconnect() {
        localError = nil
        do { try installBackend(); try launchBackend() } catch { localError = error.localizedDescription }
        refresh()
    }

    func refresh() {
        guard !isReading else { return }
        isReading = true
        let url = home.appendingPathComponent("state.json")
        DispatchQueue.global(qos: .utility).async { [weak self] in
            let result: Result<(ControlSnapshot, Date), Error>
            do {
                let values = try url.resourceValues(forKeys: [.fileSizeKey, .contentModificationDateKey])
                if (values.fileSize ?? 0) > 2_000_000 { throw LocalError.message("The controller status file is unexpectedly large.") }
                let decoder = JSONDecoder(); decoder.keyDecodingStrategy = .convertFromSnakeCase
                let snapshot = try decoder.decode(ControlSnapshot.self, from: Data(contentsOf: url))
                result = .success((snapshot, values.contentModificationDate ?? .distantPast))
            } catch { result = .failure(error) }
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.isReading = false
                switch result {
                case .success(let (snapshot, modified)):
                    let firstRead = !self.didReadSnapshot
                    self.state = snapshot
                    self.didReadSnapshot = true
                    self.snapshotAge = max(0, Date().timeIntervalSince(modified))
                    if !self.stale, let issue = snapshot.workflowIssue {
                        MacMemoryNotifications.shared.notifyWorkflow(issue)
                    }
                    if firstRead || !self.canChoosePlan || !snapshot.plans.contains(where: { $0.id == self.selectedPlan }) { self.selectedPlan = snapshot.plan }
                    if let pending = self.pendingURL, !FileManager.default.fileExists(atPath: pending.path) {
                        self.pendingURL = nil; self.pendingAction = nil
                    }
                    if self.quitWhenSafe && snapshot.safeToClose && !snapshot.active && snapshot.status.lowercased() == "safe to close" {
                        self.quitWhenSafe = false
                        AppDelegate.current?.allowQuitOnce = true
                        NSApp.terminate(nil)
                    }
                case .failure:
                    // Creation and atomic-replacement races are expected during first launch.
                    if self.didReadSnapshot { self.snapshotAge += 1 }
                }
            }
        }
    }

    func send(_ action: String) {
        guard ["start", "pause", "continue", "shutdown"].contains(action), pendingAction == nil else { return }
        do {
            let id = UUID().uuidString
            let url = home.appendingPathComponent("commands/\(id).json")
            let plan = action == "start" ? selectedPlan : state.plan
            let data = try JSONSerialization.data(withJSONObject: ["id": id, "action": action, "plan": plan], options: [.sortedKeys])
            try data.write(to: url, options: .atomic)
            pendingURL = url; pendingAction = action; localError = nil
        } catch { localError = "The request could not be saved: \(error.localizedDescription)" }
    }

    var canEditPlanner: Bool { didReadSnapshot && !stale && pendingAction == nil && !state.active && !state.planner.running && !transitional }
    var canPlayPlanner: Bool { canEditPlanner && !plannerHasUnsavedChanges && !state.planner.blocks.isEmpty && lowerStatus != "recovery needed" }
    var canSkipPlanner: Bool { didReadSnapshot && !stale && pendingAction == nil && state.planner.running && !state.planner.pendingAdvance }
    func sendPlanner(_ action: String, blocks: [PlannerBlock]? = nil) {
        guard pendingAction == nil else { return }
        do {
            let id = UUID().uuidString
            var payload: [String: Any] = ["id": id, "action": action]
            if let blocks = blocks { payload["blocks"] = blocks.map { $0.payload } }
            let url = home.appendingPathComponent("commands/\(id).json")
            try JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]).write(to: url, options: .atomic)
            pendingURL = url; pendingAction = action; localError = nil
        } catch { localError = "The planner request could not be saved: \(error.localizedDescription)" }
    }

    func selectPersonal(_ ideaID: String) {
        guard canEditPersonal, ideaID != "new" else { return }
        do {
            let id = UUID().uuidString
            let data = try JSONSerialization.data(withJSONObject: ["id": id, "action": "personal_select", "idea_id": ideaID])
            try data.write(to: home.appendingPathComponent("commands/\(id).json"), options: .atomic)
        } catch { localError = "The idea selection could not be saved: \(error.localizedDescription)" }
    }
    func submitPersonal(ideaID: String, text: String, title: String, jurisdiction: String) -> String? {
        guard canEditPersonal else { return nil }
        do {
            let id = UUID().uuidString
            let data = try JSONSerialization.data(withJSONObject: ["id": id, "action": "personal_submit", "idea_id": ideaID, "text": text, "title": title, "jurisdiction": jurisdiction, "run": true])
            try data.write(to: home.appendingPathComponent("commands/\(id).json"), options: .atomic)
            return id
        } catch { localError = "The idea could not be saved: \(error.localizedDescription)"; return nil }
    }

    func openWorkspace(pitches: Bool = false) {
        guard let path = config["workspace"] as? String else { localError = "The workspace is not configured."; return }
        var url = URL(fileURLWithPath: path, isDirectory: true)
        if pitches { url.appendPathComponent("Business Pitches", isDirectory: true) }
        NSWorkspace.shared.open(url)
    }
    func saveSettings(normal: Int, pitch: Int, searches: Int = 5, workers: Int = 1, freeRam: Int = 4) -> String? {
        do {
            let id = UUID().uuidString
            let data = try JSONSerialization.data(withJSONObject: ["id": id, "action": "settings", "settings": ["version": 1, "normal_minutes": normal, "pitch_minutes": pitch, "web_searches_per_stage": searches, "max_active_workers": workers, "free_ram_gb": freeRam]])
            try data.write(to: home.appendingPathComponent("commands/\(id).json"), options: .atomic)
            settingsSaveError = nil
            return id
        } catch { settingsSaveError = error.localizedDescription; return nil }
    }
    func openSettings() {
        AppDelegate.current?.showControls()
        showSettings = true
    }
    func openPlans() {
        guard let path = config["plans"] as? String else { return }
        let url = URL(fileURLWithPath: path, isDirectory: true)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        NSWorkspace.shared.open(url)
    }
    func openLogs() { NSWorkspace.shared.open(home.appendingPathComponent("supervisor.log")) }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    static weak var current: AppDelegate?
    weak var window: NSWindow?
    var allowQuitOnce = false
    private var dockIcon = DynamicDockIcon()
    private var smokeScheduled = false
    private var stopItem: NSStatusItem?
    private var emergencyBusy = false
    private var instanceLock: ControllerInstanceLock?
    private var reopenObserver: NSObjectProtocol?
    private var layoutAfterFullScreen: ControllerWindowLayout?
    override init() { super.init(); Self.current = self }
    func applicationDidFinishLaunching(_ notification: Notification) {
        let lock = ControllerInstanceLock()
        let home = ControlStore.shared.home
        let reopenName = Notification.Name("HermesControlReopen-" + SHA256.hash(data: Data(home.standardizedFileURL.resolvingSymlinksInPath().path.utf8)).prefix(12).map { String(format: "%02x", $0) }.joined())
        do {
            guard try lock.acquire(home: home) else {
                DistributedNotificationCenter.default().postNotificationName(reopenName, object: nil, userInfo: nil, deliverImmediately: true)
                allowQuitOnce = true; NSApp.terminate(nil); return
            }
        } catch {
            let alert = NSAlert(); alert.messageText = "Could not verify a single controller instance"
            alert.informativeText = error.localizedDescription; alert.runModal()
            allowQuitOnce = true; NSApp.terminate(nil); return
        }
        instanceLock = lock
        reopenObserver = DistributedNotificationCenter.default().addObserver(forName: reopenName, object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor in self?.showControls() }
        }
        NSApp.setActivationPolicy(.regular); NSApp.activate(ignoringOtherApps: true)
        installEmergencyButton()
        ControlStore.shared.start()
        dockIcon.start { ControlStore.shared.state.status }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { self.showControls() }
        let args = ProcessInfo.processInfo.arguments
        if args.contains("--personal-smoke-test") && args.contains("--control-home") && args.contains("--ui-smoke-test") {
            func openPersonalWhenReady(_ remaining: Int) {
                if ControlStore.shared.canEditPersonal && self.window != nil {
                    ControlStore.shared.selectedPlan = "personal"
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { NotificationCenter.default.post(name: Notification.Name("hermes-control-personal-smoke"), object: nil) }
                } else if remaining > 0 {
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { openPersonalWhenReady(remaining - 1) }
                } else { fputs("Personal UI smoke test: controller did not become ready\n", stderr) }
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { openPersonalWhenReady(20) }
        }
        if args.contains("--settings-smoke-test") && args.contains("--control-home") {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { _ = ControlStore.shared.saveSettings(normal: 45, pitch: 90, searches: 8, freeRam: 8) }
            DispatchQueue.main.asyncAfter(deadline: .now() + 2) { ControlStore.shared.openSettings() }
        }
    }
    func register(_ window: NSWindow) {
        self.window = window; window.delegate = self; window.isReleasedWhenClosed = false
        window.title = "Hermes Control 3"
        window.titleVisibility = .hidden
        if !window.titlebarAccessoryViewControllers.contains(where: { $0 is HermesTitlebarLabel }) {
            window.addTitlebarAccessoryViewController(HermesTitlebarLabel())
        }
        window.collectionBehavior.insert(.fullScreenPrimary)
        scheduleSmokeCapture()
    }
    private func installEmergencyButton() {
        let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        stopItem = item
        if let button = item.button {
            button.title = "STOP AI"
            button.image = NSImage(systemSymbolName: "stop.circle.fill", accessibilityDescription: "Emergency stop local AI")
            button.contentTintColor = .systemRed
            button.toolTip = "Click: immediately stop managed AI. Right-click: show controls or quit."
            button.target = self; button.action = #selector(menuBarClick(_:))
            button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        }
    }
    @objc private func menuBarClick(_ sender: Any?) {
        if NSApp.currentEvent?.type == .rightMouseUp {
            let menu = NSMenu()
            let open = menu.addItem(withTitle: "Show Hermes Control", action: #selector(showControls), keyEquivalent: "")
            open.target = self
            let stop = menu.addItem(withTitle: "Emergency Stop AI Now", action: #selector(emergencyStopNow), keyEquivalent: "")
            stop.target = self
            menu.addItem(.separator())
            let quit = menu.addItem(withTitle: "Quit Hermes Control…", action: #selector(quitControl), keyEquivalent: "")
            quit.target = self
            if let button = stopItem?.button { menu.popUp(positioning: nil, at: NSPoint(x: 0, y: button.bounds.height), in: button) }
        } else { emergencyStopNow() }
    }
    @objc func showControls() {
        if window == nil {
            let created = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1000, height: 680), styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView], backing: .buffered, defer: false)
            created.titleVisibility = .hidden; created.titlebarAppearsTransparent = true
            let hosting = NSHostingView(rootView: MainView(store: ControlStore.shared))
            hosting.sizingOptions = []
            created.contentView = hosting
            created.minSize = ControllerWindowLayout.minimumWindow
            created.center(); register(created)
            created.makeKeyAndOrderFront(nil)
        } else { window?.makeKeyAndOrderFront(nil) }
        NSApp.activate(ignoringOtherApps: true)
    }
    func toggleFullScreen() {
        showControls()
        window?.toggleFullScreen(nil)
    }

    func arrangeWindow(_ layout: ControllerWindowLayout) {
        showControls()
        guard let window, let screen = window.screen ?? NSScreen.main else { return }
        if window.styleMask.contains(.fullScreen) {
            layoutAfterFullScreen = layout
            window.toggleFullScreen(nil)
            return
        }
        let frame = layout.frame(in: screen.visibleFrame)
        let minimum = ControllerWindowLayout.minimumWindow
        window.minSize = NSSize(width: min(minimum.width, frame.width), height: min(minimum.height, frame.height))
        window.setFrame(frame, display: true)
    }

    func windowDidExitFullScreen(_ notification: Notification) {
        guard let layout = layoutAfterFullScreen else { return }
        layoutAfterFullScreen = nil
        arrangeWindow(layout)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showControls(); return true
    }
    @objc private func quitControl() { NSApp.terminate(nil) }
    @objc private func emergencyStopNow() {
        guard !emergencyBusy else { return }
        emergencyBusy = true; stopItem?.button?.title = "STOPPING"
        let home = ControlStore.shared.home
        let hermesHome = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".hermes")
        let runtime = hermesHome.appendingPathComponent("incubator-runtime")
        DispatchQueue.global(qos: .userInteractive).async {
            let message = EmergencyStop.run(home: home, runtime: runtime, hermesHome: hermesHome)
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.3) {
                self.emergencyBusy = false; self.stopItem?.button?.title = "STOP AI"
                self.stopItem?.button?.toolTip = message
                ControlStore.shared.pendingAction = nil
                ControlStore.shared.reconnect()
                self.showControls()
            }
        }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if allowQuitOnce { allowQuitOnce = false; return .terminateNow }
        guard ControlStore.shared.shouldWarnOnClose else { return .terminateNow }
        return closeChoice() ? .terminateNow : .terminateCancel
    }
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        // Keep the emergency button resident even when no window is visible.
        sender.orderOut(nil)
        return false
    }
    private func closeChoice() -> Bool {
        let alert = NSAlert()
        alert.messageText = "Local AI may still be working"
        alert.informativeText = "Quitting removes the menu bar emergency button. Keep Running quits this app while the controller keeps its work. Safe Shutdown saves available progress and waits for a confirmed stop. Close the window instead to keep the emergency button available."
        alert.addButton(withTitle: "Keep Running")
        alert.addButton(withTitle: "Safe Shutdown")
        alert.addButton(withTitle: "Cancel")
        alert.buttons[1].isEnabled = ControlStore.shared.pendingAction == nil
        switch alert.runModal() {
        case .alertFirstButtonReturn: return true
        case .alertSecondButtonReturn:
            let store = ControlStore.shared
            store.quitWhenSafe = true; store.send("shutdown"); return false
        default: return false
        }
    }
    private func scheduleSmokeCapture() {
        let args = ProcessInfo.processInfo.arguments
        guard !smokeScheduled, let index = args.firstIndex(of: "--ui-smoke-test"), index + 1 < args.count else { return }
        smokeScheduled = true
        let path = args[index + 1]
        let settingsTest = args.contains("--settings-smoke-test")
        let personalTest = args.contains("--personal-smoke-test")
        let sheetTest = settingsTest || personalTest
        DispatchQueue.main.asyncAfter(deadline: .now() + (personalTest ? 7 : settingsTest ? 4 : 3)) { [weak self] in
            if sheetTest, let presenting = NSApp.windows.first(where: { $0.attachedSheet != nil }) { self?.window = presenting }
            guard let self = self, let view = (sheetTest ? self.window?.attachedSheet?.contentView : self.window?.contentView) else {
                fputs("UI smoke test: no window\n", stderr)
                AppDelegate.current?.allowQuitOnce = true; NSApp.terminate(nil); return
            }
            if !sheetTest { self.window?.performClose(nil) }
            guard (sheetTest || self.window?.isVisible == false), let button = self.stopItem?.button, button.target === self else {
                fputs("UI smoke test: menu bar did not survive window close\n", stderr)
                self.allowQuitOnce = true; NSApp.terminate(nil); return
            }
            if settingsTest {
                guard ControlStore.shared.state.settings.normalMinutes == 45, ControlStore.shared.state.settings.pitchMinutes == 90, ControlStore.shared.state.settings.webSearchesPerStage == 8, ControlStore.shared.state.settings.freeRamGb == 8 else {
                    fputs("Settings IPC not confirmed\n", stderr); self.allowQuitOnce = true; NSApp.terminate(nil); return
                }
                print("SETTINGS_SHEET_AND_IPC_CONFIRMED")
            } else if personalTest {
                guard ControlStore.shared.selectedPlan == "personal", self.window?.attachedSheet != nil else {
                    fputs("Personal editor not confirmed\n", stderr); self.allowQuitOnce = true; NSApp.terminate(nil); return
                }
                print("PERSONAL_EDITOR_CONFIRMED")
            } else { print("MENUBAR_PERSISTENCE_CONFIRMED") }
            self.window?.makeKeyAndOrderFront(nil)
            if let image = button.bitmapImageRepForCachingDisplay(in: button.bounds) {
                button.cacheDisplay(in: button.bounds, to: image)
                if let data = image.representation(using: .png, properties: [:]) { try? data.write(to: URL(fileURLWithPath: path + "-menubar.png")) }
            }
            view.layoutSubtreeIfNeeded(); view.displayIfNeeded()
            if let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds) {
                view.cacheDisplay(in: view.bounds, to: bitmap)
                if let data = bitmap.representation(using: .png, properties: [:]) {
                    do {
                        let url = URL(fileURLWithPath: path)
                        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
                        try data.write(to: url, options: .atomic)
                        print("UI_SMOKE_TEST_WRITTEN: \(path)")
                    } catch { fputs("UI smoke test could not save image\n", stderr) }
                }
            }
            if sheetTest {
                if personalTest { NotificationCenter.default.post(name: Notification.Name("HermesControlClosePersonalEditor"), object: nil) }
                ControlStore.shared.showSettings = false
                if let sheet = self.window?.attachedSheet { self.window?.endSheet(sheet); sheet.orderOut(nil) }
            }
            self.allowQuitOnce = true
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) { NSApp.terminate(nil) }
        }
    }
}

struct WindowFinder: NSViewRepresentable {
    func makeNSView(context: Context) -> NSView {
        let view = NSView()
        DispatchQueue.main.async { if let window = view.window { AppDelegate.current?.register(window) } }
        return view
    }
    func updateNSView(_ view: NSView, context: Context) {
        DispatchQueue.main.async { if let window = view.window { AppDelegate.current?.register(window) } }
    }
}

struct WorkerPanel: View {
    let worker: WorkerSnapshot
    let controlStatus: String
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Text("Worker \(worker.slot + 1)").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                    Text(WorkerStageStatus.word(stage: worker.stage, activity: worker.activity, jobID: worker.jobId, control: controlStatus)).font(.system(size: 11, weight: .semibold)).foregroundStyle(accent)
                    Spacer()
                    Image(systemName: "person.crop.square").foregroundStyle(accent)
                }
                Text(worker.stage).font(.system(size: 19, weight: .semibold, design: .rounded)).lineLimit(2)
                Text(worker.activity).font(.system(size: 12)).foregroundStyle(.secondary).lineLimit(2).frame(height: 32, alignment: .topLeading)
            }.padding(18)
            Divider()
            ScrollViewReader { proxy in
                ScrollView {
                    if worker.logs.isEmpty {
                        VStack(alignment: .leading, spacing: 8) {
                            Text("No activity yet").font(.system(size: 13, weight: .medium))
                            Text("Assignments and confirmed status changes will appear here.").font(.system(size: 12)).foregroundStyle(.secondary)
                        }.frame(maxWidth: .infinity, alignment: .leading).padding(18)
                    } else {
                        LazyVStack(alignment: .leading, spacing: 12) {
                            ForEach(worker.logs) { line in
                                HStack(alignment: .top, spacing: 10) {
                                    Text(timeLabel(line.time)).font(.system(size: 10, design: .monospaced)).foregroundStyle(.tertiary).frame(width: 52, alignment: .leading)
                                    Text(line.message).font(.system(size: 12)).foregroundColor(line.color).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
                                }.id(line.id)
                            }
                        }.padding(16)
                    }
                }
                .onChange(of: worker.logs.last?.id) { id in if let id = id { proxy.scrollTo(id, anchor: .bottom) } }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Color(nsColor: .textBackgroundColor))
        .clipShape(RoundedRectangle(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).strokeBorder(Color.primary.opacity(0.08), lineWidth: 1))
    }
    private func timeLabel(_ value: String) -> String {
        if let t = value.firstIndex(of: "T") {
            let suffix = value[value.index(after: t)...]
            return String(suffix.prefix(8))
        }
        return String(value.prefix(8))
    }
}

struct MainView: View {
    @ObservedObject var store: ControlStore
    @State private var selectedPersonalID = "new"
    @State private var showPersonalEditor = false
    @State private var selectedTab = "Monitor"
    @State private var showWorkflowIssue = false
    var body: some View {
        GeometryReader { geometry in
            let scale = ControllerWindowLayout.contentScale(for: geometry.size)
            if scale > 0 {
                controls
                    .frame(width: geometry.size.width / scale, height: geometry.size.height / scale)
                    .scaleEffect(scale, anchor: .topLeading)
                    .frame(width: geometry.size.width, height: geometry.size.height, alignment: .topLeading)
                    .clipped()
            }
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .background(WindowFinder().frame(width: 0, height: 0))
        .onAppear {
            store.start()
            showWorkflowIssue = store.state.workflowIssue != nil && !store.stale
            if !store.state.personalIdeaId.isEmpty { selectedPersonalID = store.state.personalIdeaId }
        }
        .onChange(of: store.state.workflowIssue?.id) { id in
            showWorkflowIssue = id != nil && !store.stale
        }
        .onReceive(NotificationCenter.default.publisher(for: Notification.Name("HermesShowWorkflowIssue"))) { _ in
            showWorkflowIssue = store.state.workflowIssue != nil && !store.stale
        }
        .alert("Workflow needs attention", isPresented: $showWorkflowIssue, presenting: store.state.workflowIssue) { issue in
            if issue.canContinue && store.canContinue {
                Button("Continue") {
                    guard store.state.workflowIssue?.id == issue.id, store.canContinue else { return }
                    store.send("continue")
                }
            }
            Button("Open Log") { NSWorkspace.shared.open(store.home.appendingPathComponent("events.jsonl")) }
            Button("Later", role: .cancel) {}
        } message: { issue in
            Text(issue.message + (issue.canContinue ? " Would you like to continue from the saved checkpoint?" : " Open the log to review the saved failure."))
        }
        .onChange(of: store.state.personalIdeaId) { id in
            if !showPersonalEditor && !id.isEmpty { selectedPersonalID = id }
        }
        .onReceive(NotificationCenter.default.publisher(for: Notification.Name("hermes-control-personal-smoke"))) { _ in
            let args = ProcessInfo.processInfo.arguments
            guard args.contains("--personal-smoke-test"), args.contains("--control-home"), args.contains("--ui-smoke-test"), store.canEditPersonal else { return }
            selectedPersonalID = store.state.personalIdeas.contains(where: { $0.id == store.state.personalIdeaId }) ? store.state.personalIdeaId : "new"
            showPersonalEditor = true
        }
        .onReceive(NotificationCenter.default.publisher(for: Notification.Name("HermesControlClosePersonalEditor"))) { _ in showPersonalEditor = false }
        .sheet(isPresented: $showPersonalEditor) {
            PersonalIdeaEditor(store: store, idea: store.state.personalIdeas.first(where: { $0.id == selectedPersonalID }), ideaID: selectedPersonalID)
        }
        .sheet(isPresented: $store.showHelp) { HelpView() }
        .sheet(isPresented: $store.showSettings) { ControlSettingsView(store: store) }
    }
    private var controls: some View {
        VStack(alignment: .leading, spacing: 18) {
            navigationBar
            if selectedTab == "Planner" {
                header
                PlannerView(store: store)
            } else {
                VStack(alignment: .leading, spacing: 12) {
                    HStack(alignment: .center, spacing: 18) {
                        controlBar
                        header
                    }
                    HStack(spacing: 16) {
                        if store.selectedPlan == "personal" { personalBar }
                        Spacer(minLength: 0)
                        planPicker
                    }
                }
                statusCard
                HStack(spacing: 16) {
                    WorkerPanel(worker: store.state.worker(0), controlStatus: store.stale ? "Unavailable" : store.state.status)
                    WorkerPanel(worker: store.state.worker(1), controlStatus: store.stale ? "Unavailable" : store.state.status)
                }.frame(maxHeight: .infinity)
            }
            footer
        }
        .padding(.horizontal, 24)
        .padding(.bottom, 24)
    }
    private var header: some View {
        HStack(spacing: 14) {
            Spacer(minLength: 0)
            HStack(spacing: 12) {
                HermesStatusLabel(title: store.stale ? "Status unavailable" : store.state.status, color: store.statusColor)
                if !store.stale && store.state.headroomGb > 0 {
                    Divider().frame(height: 26)
                    HermesMetric(title: "Model", value: store.state.modelGb)
                    HermesMetric(title: "Headroom", value: store.state.headroomGb)
                }
            }
            .hermesSurface(padding: 9)
        }
    }
    private var navigationBar: some View {
        HStack(spacing: 10) {
            BrowserTabStrip(selection: $selectedTab)
            Spacer()
            if store.state.workflowIssue != nil && !store.stale {
                Button { showWorkflowIssue = true } label: {
                    Label("Review issue", systemImage: "exclamationmark.circle")
                }.buttonStyle(ControlButtonStyle(compact: true))
            }

            if selectedTab == "Planner" {
                Button { store.sendPlanner("planner_play") } label: { Label("Play", systemImage: "play.fill") }
                    .buttonStyle(ControlButtonStyle(prominent: true)).disabled(!store.canPlayPlanner).help(store.plannerHasUnsavedChanges ? "Save your sequence before Play" : "Run the saved sequence")
            }
            Button { store.openSettings() } label: { Image(systemName: "gearshape").font(.system(size: 16)) }
                .buttonStyle(ControlButtonStyle(compact: true)).help("Settings")
        }
        .padding(.horizontal, 24)
        .padding(.top, 6)
        .background(Color(nsColor: .controlBackgroundColor).opacity(0.65))
        .overlay(alignment: .bottom) { Rectangle().fill(Color.primary.opacity(0.12)).frame(height: 1) }
        .padding(.horizontal, -24)
    }
    private var controlBar: some View {
        HStack(spacing: 9) {
            Button { if store.selectedPlan == "personal" { showPersonalEditor = true } else { store.send("start") } } label: { Label("Start", systemImage: "play.fill").frame(width: 56) }
                .buttonStyle(ControlButtonStyle(prominent: true)).tint(accent).disabled(!store.canStart).keyboardShortcut(.return, modifiers: .command)
            Button { store.send("pause") } label: { Label("Pause", systemImage: "pause.fill").frame(width: 111) }
                .buttonStyle(ControlButtonStyle()).disabled(!store.canPause).keyboardShortcut("p", modifiers: .command)
            Button { if store.selectedPlan == "personal" { showPersonalEditor = true } else if store.state.plan == "personal" { selectedPersonalID = store.state.personalIdeaId.isEmpty ? "new" : store.state.personalIdeaId; showPersonalEditor = true } else { store.send("continue") } } label: { Label("Continue", systemImage: "playpause.fill").frame(width: 102) }
                .buttonStyle(ControlButtonStyle()).disabled(!store.canContinue).keyboardShortcut("r", modifiers: .command)
            Button { store.send("shutdown") } label: { Label("Safe Shutdown", systemImage: "power").frame(width: 116) }
                .buttonStyle(ControlButtonStyle()).tint(.red).disabled(!store.canShutdown)
        }.controlSize(.large)
    }
    private var planPicker: some View {
        Picker("Plan", selection: $store.selectedPlan) {
            ForEach(store.state.plans) { plan in Text(plan.title).tag(plan.id) }
        }.pickerStyle(.menu).frame(width: 205).disabled(!store.canChoosePlan)
    }
    private var personalBar: some View {
        HStack(alignment: .center, spacing: 9) {
            HStack(spacing: 9) {
            Text("Idea").font(.system(size: 13)).frame(width: 80, alignment: .center)
            Picker("Idea", selection: $selectedPersonalID) {
                Text("New idea").tag("new")
                ForEach(store.state.personalIdeas) { idea in Text(idea.title).tag(idea.id) }
            }.labelsHidden().pickerStyle(.menu).frame(width: 135, alignment: .leading).disabled(!store.canEditPersonal)
            .onChange(of: selectedPersonalID) { id in if id != "new" { store.selectPersonal(id) } }
            }.frame(width: 224, alignment: .leading)
            Button { showPersonalEditor = true } label: {
                Text(selectedPersonalID == "new" ? "Enter idea…" : "Open / update…").frame(width: 102)
            }
                .buttonStyle(ControlButtonStyle())
                .disabled(!store.canEditPersonal)
            if let idea = store.state.personalIdeas.first(where: { $0.id == selectedPersonalID }) {
                Text("Version \(idea.version) · \(idea.status)").font(.system(size: 12)).foregroundStyle(.secondary).lineLimit(1)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
    }

    private var statusCard: some View {
        HStack(alignment: .top, spacing: 11) {
            Image(systemName: store.state.safeToClose && !store.state.active ? "checkmark.shield" : "waveform.path")
                .foregroundStyle(store.statusColor).font(.system(size: 16)).frame(width: 20).padding(.top, 1)
            VStack(alignment: .leading, spacing: 5) {
                Text(store.localError ?? (store.stale ? "The controller has not updated recently. Its current activity is unknown; do not assume work stopped." : store.state.detail))
                    .font(.system(size: 12)).fixedSize(horizontal: false, vertical: true)
                if !store.state.planErrors.isEmpty {
                    Text("Plans need attention: " + store.state.planErrors.joined(separator: "; ")).font(.system(size: 11)).foregroundStyle(.orange)
                }
                if let pending = store.pendingAction {
                    Text("\(pending == "shutdown" ? "Safe shutdown" : pending.capitalized) requested. Waiting for confirmation…")
                        .font(.system(size: 11)).foregroundStyle(.secondary)
                }
                if !store.state.project.isEmpty {
                    Text("Project: \(URL(fileURLWithPath: store.state.project).lastPathComponent)")
                        .font(.system(size: 10, design: .monospaced)).foregroundStyle(.secondary).lineLimit(1)
                }
            }
            Spacer(minLength: 0)
            if store.stale || store.localError != nil {
                Button("Reconnect") { store.reconnect() }.buttonStyle(ControlButtonStyle(compact: true)).font(.system(size: 11))
            }
        }.padding(13).frame(maxWidth: .infinity, alignment: .leading)
            .background(store.statusColor.opacity(0.065)).clipShape(RoundedRectangle(cornerRadius: 10))
    }
    private var footer: some View {
        HStack(spacing: 16) {
            Text("Research only. Launches and spending need your approval.").font(.system(size: 10)).foregroundStyle(.secondary).lineLimit(1).layoutPriority(-1)
            Spacer()
            Button("Plans folder") { store.openPlans() }.buttonStyle(ControlButtonStyle(compact: true))
            Button("Pitches") { store.openWorkspace(pitches: true) }.buttonStyle(ControlButtonStyle(compact: true))
            Button("Workspace") { store.openWorkspace() }.buttonStyle(ControlButtonStyle(compact: true))
            Text("V\(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?")(\(Bundle.main.object(forInfoDictionaryKey: "HermesIteration") as? Int ?? 0))").font(.system(size: 10, design: .monospaced)).foregroundStyle(.secondary).fixedSize()
            Button { store.showHelp = true } label: { Image(systemName: "questionmark.circle") }.buttonStyle(ControlButtonStyle(compact: true)).help("How the controls work")
        }.font(.system(size: 11))
    }
}

struct PersonalIdeaEditor: View {
    @ObservedObject var store: ControlStore
    let idea: PersonalIdeaSnapshot?
    let ideaID: String
    @Environment(\.dismiss) private var dismiss
    @State private var title = ""
    @State private var jurisdiction = ""
    @State private var text = ""
    @State private var waitingID: String?
    @State private var errorText: String?
    private var isNew: Bool { ideaID == "new" }
    private var hasText: Bool { !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }
    private var valid: Bool { (!isNew || hasText) && text.count <= 12000 && title.count <= 60 && title.split(whereSeparator: { $0.isWhitespace }).count <= 2 && jurisdiction.count <= 200 }
    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text(isNew ? "New personal idea" : (idea?.title ?? "Personal idea")).font(.system(size: 24, weight: .bold, design: .rounded))
            ScrollView {
            VStack(alignment: .leading, spacing: 16) {
            if let idea = idea, !idea.summary.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Saved idea · Version \(idea.version)").font(.headline)
                    ScrollView { Text(idea.summary).font(.callout).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading) }.frame(maxHeight: 100)
                }
            }
            HStack {
                TextField("Short title (optional, 1–2 words)", text: $title)
                TextField("Location / jurisdiction (optional)", text: $jurisdiction)
            }.textFieldStyle(.roundedBorder)
            Text(isNew ? "Enter your idea and what you want to achieve." : "What would you like to add, change, or investigate?").font(.headline)
            TextEditor(text: $text).font(.system(size: 13)).frame(minHeight: 210, maxHeight: 280)
                .padding(6).overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.primary.opacity(0.15)))
                .accessibilityLabel(isNew ? "Your idea" : "Idea updates")
            HStack {
                Text(isNew ? "Practical approach → three criticism-and-repair rounds → owner-review pitch." : "Add an update to create a new version, or leave it blank to open or resume saved work.")
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                Spacer()
                Text("\(text.count)/12,000").font(.caption).foregroundStyle(.secondary)
            }
            if let error = errorText { Text(error).font(.callout).foregroundStyle(.red) }
            if title.split(whereSeparator: { $0.isWhitespace }).count > 2 { Text("Use a one- or two-word title.").font(.callout).foregroundStyle(.orange) }
            if waitingID != nil { Text("Saving your idea and preparing its saved workflow…").font(.callout).foregroundStyle(.secondary) }
            }.frame(maxWidth: .infinity, alignment: .leading)
            }.frame(maxHeight: 510)
            HStack {
                Button("Cancel") { dismiss() }.buttonStyle(ControlButtonStyle(compact: true)).keyboardShortcut(.cancelAction).disabled(waitingID != nil)
                Spacer()
                Button(isNew ? "Start review" : hasText ? "Review update" : "Open saved work") {
                    errorText = nil
                    waitingID = store.submitPersonal(ideaID: ideaID, text: text, title: title, jurisdiction: jurisdiction)
                    if waitingID == nil { errorText = store.localError ?? "The controller is not ready. Close this screen and reconnect." }
                }.buttonStyle(ControlButtonStyle(prominent: true)).tint(accent).keyboardShortcut(.defaultAction)
                    .disabled(!valid || waitingID != nil || !store.canEditPersonal)
            }
        }.padding(24).frame(width: 650).background(Color(nsColor: .windowBackgroundColor))
        .onAppear { title = idea?.title ?? ""; jurisdiction = idea?.jurisdiction ?? "" }
        .onChange(of: store.state.personalRequestId) { id in
            guard waitingID == id else { return }
            waitingID = nil
            if store.state.personalError.isEmpty { dismiss() } else { errorText = store.state.personalError }
        }
        .interactiveDismissDisabled(waitingID != nil)
    }
}

struct SettingInfoButton: View {
    let title: String
    let explanation: String
    @State private var showing = false
    var body: some View {
        Button { showing.toggle() } label: {
            Image(systemName: "info.circle").foregroundStyle(.secondary)
        }.buttonStyle(ControlButtonStyle(compact: true)).help("About " + title)
        .accessibilityLabel("About " + title)
        .popover(isPresented: $showing, arrowEdge: .trailing) {
            VStack(alignment: .leading, spacing: 10) {
                Text(title).font(.headline)
                Text(explanation).font(.callout).fixedSize(horizontal: false, vertical: true)
            }.padding(18).frame(width: 350)
        }
    }
}

struct ControlSettingsView: View {
    @ObservedObject var store: ControlStore
    @Environment(\.dismiss) private var dismiss
    @State private var normal = "10"
    @State private var pitch = "30"
    @State private var searches = "5"
    @State private var workers = 1
    @State private var freeRam = "4"
    @State private var waitingId: String?
    @State private var saved = false
    @State private var errorText: String?
    private var valid: Bool {
        guard let n = Int(normal), let p = Int(pitch), let w = Int(searches), let r = Int(freeRam) else { return false }
        return (1...1440).contains(n) && (1...1440).contains(p) && (1...100).contains(w) && (2...8).contains(r)
    }
    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            Text("Settings").font(.system(size: 24, weight: .bold, design: .rounded))
            ScrollView {
            VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 10) {
                HStack { Text("Stage time limits").font(.headline); SettingInfoButton(title: "Stage time limits", explanation: "Use whole minutes from 1 to 1,440 (24 hours). Saving applies to current and future stages, including custom plans. Time already spent on a stage still counts; lowering its limit can stop it immediately."); Spacer() }
                VStack(alignment: .leading, spacing: 14) {
                    HStack { Text("Normal stages"); Spacer(); TextField("Minutes", text: $normal).frame(width: 75); Text("minutes") }
                    HStack { Text("Pitch writing"); Spacer(); TextField("Minutes", text: $pitch).frame(width: 75); Text("minutes") }
                }
            }
            VStack(alignment: .leading, spacing: 10) {
                HStack { Text("Web research").font(.headline); SettingInfoButton(title: "Web research", explanation: "1–100 searches per worker stage attempt; retries get a new budget. Saving updates active workers; searches already used still count. Page extraction stays capped at 4 pages. Stage time and other Hermes limits still apply."); Spacer() }
                HStack { Text("Searches per stage"); Spacer(); Text(searches).monospacedDigit() }
                Slider(value: Binding(get: { Double(searches) ?? 5 }, set: { searches = String(Int($0.rounded())) }), in: 1...100, step: 1).labelsHidden().accessibilityLabel("Web searches per stage").accessibilityValue(searches + " searches")
            }
            VStack(alignment: .leading, spacing: 10) {
                HStack { Text("Active workers").font(.headline); SettingInfoButton(title: "Active workers", explanation: "Agent roles and criticism stages stay separate. Changing worker mode requires Safe Shutdown first, then Save and Continue. Two-agent mode uses smaller inference bursts; single-agent mode can use a larger cache when memory permits. Both share one inference stream."); Spacer() }
                Picker("Active workers", selection: $workers) {
                    Text("1 — lower memory use").tag(1)
                    Text("2 — simultaneous contexts").tag(2)
                }
            }
            VStack(alignment: .leading, spacing: 10) {
                HStack { Text("Free RAM reserve").font(.headline); SettingInfoButton(title: "Free RAM reserve", explanation: "2–8 GB; applies while running. Default 4 GB. Usage is measured against system memory budget (physical RAM minus this reserve). 85% is optimal/full speed; 90% is watch/full speed with closer checks. Slowdown: slight at 95%, medium at 97%, heavy at 99%, extreme at 100%. Below the reserve, AI freezes for up to 10 seconds to evaluate recovery, then shuts down if needed. The 2 GB emergency floor stops AI immediately at the next check. Slowing does not release model memory. A 2 GB reserve leaves no recovery margin above the emergency floor. The memory guard and emergency stop remain active. A stalled worker or another Hermes limit may stop work sooner."); Spacer() }
                HStack { Text("Keep available for the Mac"); Spacer(); Text(freeRam + " GB").monospacedDigit() }
                Slider(value: Binding(get: { Double(freeRam) ?? 4 }, set: { freeRam = String(Int($0.rounded())) }), in: 2...8, step: 1).labelsHidden().accessibilityLabel("Free RAM reserve").accessibilityValue(freeRam + " gigabytes")
            }
            MacNotificationSettings()
            if let error = errorText ?? (store.state.settingsError.isEmpty ? nil : store.state.settingsError) { Text(error).foregroundStyle(.red).font(.callout) }
            if waitingId != nil { Text(store.stale ? "Controller unavailable. Reconnect before saving again." : "Saving… waiting for the controller.").font(.callout) }
            if saved { Text("Saved. Limits are active and will be remembered.").foregroundStyle(controlLogText).font(.callout) }
            }.frame(maxWidth: .infinity, alignment: .leading)
            }.frame(height: 440)
            HStack {
                Button("Restore defaults") { normal = "10"; pitch = "30"; searches = "5"; workers = 1; freeRam = "4"; saved = false }.buttonStyle(ControlButtonStyle(compact: true)).disabled(waitingId != nil)
                Spacer()
                Button("Done") { dismiss() }.buttonStyle(ControlButtonStyle(compact: true)).keyboardShortcut(.cancelAction)
                Button("Save") {
                    guard let n = Int(normal), let p = Int(pitch), let w = Int(searches), let r = Int(freeRam) else { return }
                    saved = false; errorText = nil
                    waitingId = store.saveSettings(normal: n, pitch: p, searches: w, workers: workers, freeRam: r)
                    if waitingId == nil { errorText = store.settingsSaveError }
                }.keyboardShortcut(.defaultAction).disabled(!valid || waitingId != nil || !store.didReadSnapshot || store.stale)
            }
        }.padding(26).frame(width: 540).background(Color(nsColor: .windowBackgroundColor))
        .onAppear { normal = String(store.state.settings.normalMinutes); pitch = String(store.state.settings.pitchMinutes); searches = String(store.state.settings.webSearchesPerStage); workers = store.state.settings.maxActiveWorkers; freeRam = String(store.state.settings.freeRamGb) }
        .onChange(of: store.state.settingsRequestId) { id in
            if waitingId == id { waitingId = nil; saved = store.state.settingsError.isEmpty }
        }
        .onChange(of: normal) { _ in saved = false }
        .onChange(of: freeRam) { _ in saved = false }
        .onChange(of: pitch) { _ in saved = false }
        .onChange(of: searches) { _ in saved = false }
        .onChange(of: workers) { _ in saved = false }
    }
}

struct HelpView: View {
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        VStack(alignment: .leading, spacing: 17) {
            Text("You stay in control").font(.system(size: 23, weight: .bold, design: .rounded))
            Text("Start begins the selected plan. Connection check runs a small test; Business incubator works through the saved research plan. Use Plans folder to add a folder containing plan.json, instructions.md and optional attachments. Valid plans appear automatically and run ordered stages through Hermes.")
            Text("Pause prevents new assignments. Active workers may finish their current stage and save it; the app shows Pausing until that is confirmed.")
            Text("Continue restores the saved plan. Completed stages are retained; interrupted or failed work may need a retry.")
            Text("Safe Shutdown saves available progress, stops active requests, and unloads the model. Wait for Safe to close before assuming services are stopped.")
            Text("The red STOP AI button in the Mac menu bar stops managed AI immediately. It may lose unsaved work. Closing this window keeps the button available; quitting the app removes it. After an emergency stop, use Safe Shutdown to check cleanup before continuing.")
            Text("The two workers share one model and take turns generating answers. These panels show actual assignments and events, not private internal thoughts.")
                .foregroundStyle(.secondary)
            HStack { Button("Open local log") { ControlStore.shared.openLogs() }; Spacer(); Button("Done") { dismiss() }.keyboardShortcut(.defaultAction) }
        }.font(.system(size: 13)).padding(28).frame(width: 540)
    }
}

#if !HERMES_HANDS
@main
struct HermesControlApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var delegate
    @StateObject private var store = ControlStore.shared
    var body: some Scene {
        // AppDelegate owns the sole main window; no second SwiftUI window is created.
        Settings { EmptyView() }
        .commands {
            CommandGroup(replacing: .newItem) { }
            CommandGroup(replacing: .appSettings) { Button("Settings…") { store.openSettings() }.keyboardShortcut(",", modifiers: .command) }
            CommandMenu("Window Layout") {
                Button("Toggle Full Screen") { delegate.toggleFullScreen() }
                    .keyboardShortcut("f", modifiers: [.control, .command])
                Divider()
                ForEach(ControllerWindowLayout.allCases) { layout in
                    Button(layout.rawValue) { delegate.arrangeWindow(layout) }
                }
            }
            CommandMenu("Workspace") {
                Button("Open Pitches Folder") { store.openWorkspace(pitches: true) }
                Button("Open Research Workspace") { store.openWorkspace() }
                Divider()
                Button("Open Controller Log") { store.openLogs() }
            }
            CommandGroup(replacing: .help) { Button("Hermes Control Help") { store.showHelp = true } }
        }
    }
}

#endif
