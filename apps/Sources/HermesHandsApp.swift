#if HERMES_HANDS
import AppKit
import SwiftUI
import UniformTypeIdentifiers

@MainActor
final class HandsAppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    static weak var current: HandsAppDelegate?
    private var window: NSWindow?
    private let dock = DynamicDockIcon()
    private let instance = ControllerInstanceLock()

    func applicationDidFinishLaunching(_ notification: Notification) {
        Self.current = self
        do {
            guard try instance.acquire(home: HandsStore.shared.home) else { NSApp.terminate(nil); return }
        } catch {
            NSAlert(error: error).runModal()
            NSApp.terminate(nil)
            return
        }
        HandsStore.shared.restore()
        dock.start { "Stopped" }
        showWindow()
    }

    func showWindow() {
        if window == nil {
            let created = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 940, height: 650),
                                   styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                                   backing: .buffered, defer: false)
            created.title = "Hermes Hands"
            created.minSize = NSSize(width: 740, height: 550)
            created.collectionBehavior.insert(.fullScreenPrimary)
            created.isReleasedWhenClosed = false
            created.delegate = self
            let content = NSHostingView(rootView: HandsView(store: HandsStore.shared))
            content.sizingOptions = []
            created.contentView = content
            created.center()
            window = created
        }
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showWindow()
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard HandsStore.shared.busy else { return .terminateNow }
        let alert = NSAlert()
        alert.messageText = "A local action is still running"
        alert.informativeText = "Use Stop action or wait for it to finish before quitting."
        alert.runModal()
        return .terminateCancel
    }
}

#if !HANDS_PREVIEW
@main
struct HermesHandsApp: App {
    @NSApplicationDelegateAdaptor(HandsAppDelegate.self) private var delegate
    var body: some Scene {
        Settings { EmptyView() }
            .commands { CommandGroup(replacing: .newItem) {} }
    }
}

#endif

struct HandsToolRow: Decodable, Identifiable {
    let name: String
    let status: String
    let detail: String
    var id: String { name }
}

struct HandsView: View {
    @ObservedObject var store: HandsStore
    @State private var tab: String
    @State private var action = HandsAction.openWebsite
    @State private var target = ""
    @State private var app = "Finder"
    @State private var importing = false
    @State private var approval: HandsJob?
    @State private var sessionApproval = false
    private let tools: [HandsToolRow]

    init(store: HandsStore, initialTab: String = "Queue", toolRows: [HandsToolRow]? = nil) {
        self.store = store
        _tab = State(initialValue: initialTab)
        if let toolRows {
            self.tools = toolRows
        } else if let url = Bundle.main.url(forResource: "HandsToolSurvey", withExtension: "json"),
                  let data = try? Data(contentsOf: url) {
            self.tools = (try? JSONDecoder().decode([HandsToolRow].self, from: data)) ?? []
        } else {
            self.tools = []
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack(spacing: 12) {
                Image(systemName: "hand.raised.fill").font(.system(size: 23)).foregroundStyle(.cyan)
                VStack(alignment: .leading, spacing: 3) {
                    Text("Hermes Hands").font(.title2.weight(.semibold))
                    Text("Review and run local actions on this Mac.").font(.callout).foregroundStyle(.secondary)
                }
                Spacer()
                HermesStatusLabel(title: store.busy ? "Action running" : "Ready",
                                  color: store.busy ? .orange : .green)
            }
            HStack(spacing: 12) {
                Picker("Workspace", selection: $tab) {
                    Text("Queue").tag("Queue")
                    Text("Tools").tag("Tools")
                    Text("Results").tag("Results")
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .frame(width: 244)
                Spacer()
                if store.busy { Button("Stop action", role: .destructive) { store.stop() } }
            }
            Divider()
            if tab == "Queue" { queueView }
            else if tab == "Tools" { toolsView }
            else { resultsView }
            if let error = store.error {
                Text(error).font(.callout).foregroundStyle(.red).textSelection(.enabled)
            }
            Divider()
            HStack {
                Text("H2 · V\(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?")").font(.system(.caption, design: .monospaced)).foregroundStyle(.secondary)
                Spacer()
                Button("Open Hands folder") { NSWorkspace.shared.open(store.home) }
                    .buttonStyle(ControlButtonStyle(compact: true))
            }
        }
        .padding(24).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Color(nsColor: .windowBackgroundColor))
        .fileImporter(isPresented: $importing, allowedContentTypes: [.json]) { result in
            switch result {
            case .success(let url): store.importRequests(url)
            case .failure(let error): store.error = error.localizedDescription
            }
        }
        .confirmationDialog("Run this local action?", isPresented: Binding(
            get: { approval != nil }, set: { if !$0 { approval = nil } }
        ), titleVisibility: .visible, presenting: approval) { job in
            Button("Run action") { store.run(job.id) }
            Button("Cancel", role: .cancel) {}
        } message: { job in
            Text("\(job.request.action.title)\n\(job.request.target)")
        }
        .alert("Open a supervised Hermes session?", isPresented: $sessionApproval) {
            Button("Open Terminal") {
                if let script = Bundle.main.url(forResource: "Hermes Hands Session", withExtension: "command"),
                   !NSWorkspace.shared.open(script) { store.error = "Terminal could not open the Hands session." }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("This local Qwen session enables web, browser, file, terminal and computer-use tools. Use it for a task you can supervise. The guarded model service must be available.")
        }
    }

    private var queueView: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Picker("Action", selection: $action) {
                    ForEach(HandsAction.allCases) { Text($0.title).tag($0) }
                }.frame(width: 195)
                if action == .openApp {
                    Picker("App", selection: $app) {
                        ForEach(HandsAction.apps.keys.sorted(), id: \.self) { Text($0).tag($0) }
                    }
                } else {
                    TextField(action == .runShortcut ? "Exact name of your shortcut" : "https://example.com", text: $target)
                        .textFieldStyle(.roundedBorder)
                }
                Button("Add to queue") {
                    store.enqueue([HandsRequest(action: action, target: action == .openApp ? app : target)])
                }.buttonStyle(ControlButtonStyle(prominent: true))
                Button("Import JSON…") { importing = true }
                    .buttonStyle(ControlButtonStyle())
            }
            .hermesSurface()
            HStack {
                Text("Action queue").font(.headline)
                Spacer()
                Text("\(store.jobs.filter { $0.state == .waiting }.count) awaiting review")
                    .font(.caption.monospacedDigit()).foregroundStyle(.secondary)
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 9) {
                    if store.jobs.isEmpty {
                        VStack(spacing: 6) {
                            Image(systemName: "tray").font(.title2).accessibilityHidden(true)
                            Text("No actions queued").font(.headline).foregroundStyle(.primary)
                            Text("Add an action above or import a JSON queue.").font(.callout)
                        }
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 30)
                        .hermesSurface()
                    }
                    ForEach(store.jobs) { job in
                        HStack {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(job.request.action.title).font(.headline)
                                Text(job.request.target).font(.callout).lineLimit(2).textSelection(.enabled)
                                if !job.result.isEmpty { Text(job.result).font(.caption).foregroundStyle(.secondary) }
                            }
                            Spacer()
                            HermesStatusLabel(title: job.state.rawValue.capitalized, color: jobColor(job.state))
                            if job.state == .waiting {
                                Button("Review & Run") { approval = job }
                                    .buttonStyle(ControlButtonStyle()).disabled(store.busy)
                            }
                            Button { store.remove(job.id) } label: { Image(systemName: "trash") }
                                .buttonStyle(ControlButtonStyle(compact: true)).disabled(store.busy).help("Remove queue entry")
                        }
                        .hermesSurface()
                    }
                }.padding(2)
            }
        }
    }

    private func jobColor(_ state: HandsJob.State) -> Color {
        switch state {
        case .waiting: return .secondary
        case .running: return .orange
        case .completed: return .green
        case .failed: return .red
        }
    }

    private var toolsView: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Tool checks on this Mac").font(.headline)
                Spacer()
                Button("Open Privacy & Security") {
                    NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security")!)
                }.buttonStyle(ControlButtonStyle())
                Button("Open Hermes Session") { sessionApproval = true }
                    .buttonStyle(ControlButtonStyle(prominent: true))
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 10) {
                    ForEach(tools) { tool in
                        VStack(alignment: .leading, spacing: 4) {
                            HStack {
                                Text(tool.name).font(.headline)
                                Spacer()
                                Text(tool.status).font(.caption.bold()).foregroundStyle(.secondary)
                            }
                            Text(tool.detail).font(.callout).foregroundStyle(.secondary)
                        }
                        .hermesSurface()
                    }
                }
            }
        }
    }

    private var resultsView: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Action results").font(.headline)
                Spacer()
                Button("Open saved pages") {
                    NSWorkspace.shared.open(store.home.appendingPathComponent("Results", isDirectory: true))
                }.buttonStyle(ControlButtonStyle())
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 12) {
                    let results = store.jobs.filter { !$0.result.isEmpty }
                    if results.isEmpty { Text("Results appear after an action runs.").foregroundStyle(.secondary) }
                    ForEach(results) { job in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(job.request.action.title + " · " + job.state.rawValue.capitalized).font(.headline)
                            Text(job.request.target).font(.callout).textSelection(.enabled)
                            Text(job.result).font(.caption).foregroundStyle(.secondary).textSelection(.enabled)
                        }.frame(maxWidth: .infinity, alignment: .leading)
                            .hermesSurface()
                    }
                }
            }
        }
    }
}
#endif
