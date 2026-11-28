import SwiftUI
import UniformTypeIdentifiers

struct PlannerBlock: Decodable, Identifiable, Equatable {
    var id = UUID().uuidString
    var plan = "incubator"
    var ideaId: String? = nil
    var mode = "timed"
    var minutes = 120
    var payload: [String: Any] {
        var value: [String: Any] = ["id": id, "plan": plan, "mode": mode, "minutes": minutes]
        if let ideaId = ideaId, !ideaId.isEmpty { value["idea_id"] = ideaId }
        return value
    }
}
struct PlannerSnapshot: Decodable {
    var blocks: [PlannerBlock] = []
    var running = false
    var index = 0
    var pendingAdvance = false
    var error = ""
    var elapsedSeconds: Double = 0
    enum CodingKeys: String, CodingKey { case blocks, running, index, pendingAdvance, error, elapsedSeconds }
    init() {}
    init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        blocks = try c.decodeIfPresent([PlannerBlock].self, forKey: .blocks) ?? []
        running = try c.decodeIfPresent(Bool.self, forKey: .running) ?? false
        index = try c.decodeIfPresent(Int.self, forKey: .index) ?? 0
        pendingAdvance = try c.decodeIfPresent(Bool.self, forKey: .pendingAdvance) ?? false
        error = try c.decodeIfPresent(String.self, forKey: .error) ?? ""
        elapsedSeconds = try c.decodeIfPresent(Double.self, forKey: .elapsedSeconds) ?? 0
    }
}

struct ControlButtonStyle: ButtonStyle {
    var prominent = false
    var compact = false
    @Environment(\.isEnabled) private var enabled
    func makeBody(configuration: Configuration) -> some View {
        HoverButtonBody(configuration: configuration, prominent: prominent, compact: compact, enabled: enabled)
    }
    private struct HoverButtonBody: View {
        let configuration: ButtonStyle.Configuration
        let prominent: Bool
        let compact: Bool
        let enabled: Bool
        @State private var hovering = false
        private var activeHover: Bool { enabled && hovering }
        var body: some View {
            configuration.label
                .padding(.horizontal, compact ? 5 : 12).padding(.vertical, compact ? 4 : 8)
                .foregroundStyle(prominent ? Color.white : Color.primary)
                .background(RoundedRectangle(cornerRadius: 7).fill(prominent ? Color(red: 0.13, green: 0.43, blue: 0.39).opacity(activeHover ? 0.83 : 1) : Color.primary.opacity(activeHover ? 0.11 : compact ? 0 : 0.055)))
                .overlay(RoundedRectangle(cornerRadius: 7).strokeBorder(Color.primary.opacity(activeHover ? 0.22 : compact ? 0 : 0.10), lineWidth: 1))
                .opacity(enabled ? (configuration.isPressed ? 0.75 : 1) : 0.38)
                .animation(.easeOut(duration: 0.12), value: activeHover)
                .onHover { hovering = $0 }
        }
    }
}

struct PlannerView: View {
    @ObservedObject var store: ControlStore
    @State private var blocks: [PlannerBlock] = []
    @State private var dragging: String?
    @State private var dirty = false
    @State private var saving = false
    private var editable: Bool { store.canEditPlanner && !saving }
    private var valid: Bool { blocks.allSatisfy { $0.plan != "personal" || !($0.ideaId ?? "").isEmpty } }
    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Your plan sequence").font(.headline)
                    Text("Drag blocks to reorder. Each block saves its work before the next starts.").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Button { store.sendPlanner("planner_pause") } label: { Label("Pause", systemImage: "pause.fill") }
                    .disabled(!store.canPause || !store.state.planner.running)
                Button { store.sendPlanner("planner_skip") } label: { Label("Safely Skip", systemImage: "forward.end.fill") }
                    .disabled(!store.canSkipPlanner)
                    .help("Stop assigning work, finish and save the active stage, then start the next block.")
                Button { store.send("shutdown") } label: { Label("Safe Shutdown", systemImage: "power") }.disabled(!store.canShutdown)
            }.buttonStyle(ControlButtonStyle())
            if store.state.planner.pendingAdvance {
                Label("Saving the current stage before advancing…", systemImage: "clock").font(.callout).foregroundStyle(.orange)
            }
            if !store.state.planner.error.isEmpty { Text(store.state.planner.error).font(.callout).foregroundStyle(.red) }
            if let error = store.localError { Text(error).font(.callout).foregroundStyle(.red) }
            ScrollView {
                LazyVStack(spacing: 0) {
                    if blocks.isEmpty {
                        Text("Add a block to choose what Hermes works on first.").foregroundStyle(.secondary).frame(maxWidth: .infinity).padding(35)
                    }
                    ForEach(Array(blocks.enumerated()), id: \.element.id) { index, block in
                        blockView(index: index)
                            .onDrag { guard editable else { return NSItemProvider() }; dragging = block.id; return NSItemProvider(object: block.id as NSString) }
                            .onDrop(of: [UTType.text], delegate: PlannerBlockDrop(target: block.id, blocks: $blocks, dragging: $dragging, dirty: $dirty, enabled: editable))
                        if index < blocks.count - 1 {
                            Image(systemName: "arrow.down").font(.system(size: 15, weight: .semibold)).foregroundStyle(.secondary).padding(.vertical, 5)
                        }
                    }
                }.padding(4)
            }.frame(maxHeight: .infinity)
            HStack {
                Button { blocks.append(PlannerBlock()); dirty = true } label: { Label("Add block", systemImage: "plus") }.disabled(!editable || blocks.count >= 30)
                Button("Add pause") { blocks.append(PlannerBlock(plan: "pause", minutes: 10)); dirty = true }.disabled(!editable || blocks.count >= 30)
                Button("Return to incubator") { blocks.append(PlannerBlock(plan: "incubator", mode: "until_finished")); dirty = true }.disabled(!editable || blocks.count >= 30)
                Spacer()
                Text(saving ? "Saving sequence…" : dirty ? "Unsaved changes — save before Play" : store.state.planner.running ? "Sequence running · block \(store.state.planner.index + 1)" : "Saved sequence").font(.caption).foregroundStyle(.secondary)
                Button("Save sequence") { saving = true; store.sendPlanner("planner_save", blocks: blocks) }.disabled(!editable || !valid || !dirty)
            }.buttonStyle(ControlButtonStyle())
            Text("Time limits stop new assignments at the deadline; a running stage may finish afterward. Add an incubator block to return to it. The sequence stops after its final block.")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
        .onAppear { blocks = store.state.planner.blocks; dirty = false; store.plannerHasUnsavedChanges = false }
        .onChange(of: dirty) { value in store.plannerHasUnsavedChanges = value }
         .onChange(of: blocks) { draft in if draft != store.state.planner.blocks { dirty = true } }
        .onChange(of: store.state.planner.blocks) { saved in
            if saving && saved == blocks { saving = false; dirty = false }
            else if !dirty && !saving { blocks = saved }
        }
        .onChange(of: store.state.updatedAt) { _ in
            if saving && store.state.planner.blocks == blocks { saving = false; dirty = false }
            else if saving && !store.state.planner.error.isEmpty { saving = false }
        }
        .onChange(of: store.localError) { error in if saving && error != nil { saving = false } }
    }
    private func binding(for id: String) -> Binding<PlannerBlock> {
        Binding(get: { blocks.first(where: { $0.id == id }) ?? PlannerBlock(id: id) }, set: { value in
            guard let index = blocks.firstIndex(where: { $0.id == id }) else { return }
            blocks[index] = value; dirty = true
        })
    }
    @ViewBuilder private func blockView(index: Int) -> some View {
        let block = blocks[index]
        let binding = binding(for: block.id)
        let current = store.state.planner.running && store.state.planner.index == index
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                Image(systemName: "line.3.horizontal").foregroundStyle(editable ? Color.secondary : Color.secondary.opacity(0.4)).help("Drag to reorder")
                Text("\(index + 1)").font(.headline).frame(width: 22)
                Picker("Plan", selection: binding.plan) {
                    Text("Planned pause").tag("pause")
                    ForEach(store.state.plans) { plan in Text(plan.title).tag(plan.id) }
                }.frame(maxWidth: 280).disabled(!editable)
                if current { Text(store.state.planner.pendingAdvance ? "Saving…" : "Active").font(.caption.bold()).foregroundStyle(.green) }
                Spacer()
                Button { blocks.removeAll { $0.id == block.id }; dirty = true } label: { Image(systemName: "trash") }.buttonStyle(ControlButtonStyle(compact: true)).disabled(!editable).help("Remove block")
            }
            HStack(spacing: 14) {
                if block.plan == "personal" {
                    Picker("Idea", selection: Binding(get: { binding.wrappedValue.ideaId ?? "" }, set: { binding.wrappedValue.ideaId = $0; dirty = true })) {
                        Text("Choose saved idea").tag("")
                        ForEach(store.state.personalIdeas) { idea in Text(idea.title).tag(idea.id) }
                    }.frame(maxWidth: 250).disabled(!editable)
                }
                if block.plan == "pause" {
                    Text("Cool off for").font(.callout)
                } else {
                Picker("Run", selection: binding.mode) {
                    Text("For a duration").tag("timed")
                    Text("Until finished").tag("until_finished")
                }.frame(width: 220).disabled(!editable)
                }
                if block.mode == "timed" || block.plan == "pause" {
                    PlannerDurationControl(minutes: binding.minutes).disabled(!editable)
                } else if block.plan == "incubator" {
                    Text("One complete incubator cycle").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
            }.padding(.leading, 34)
        }.onChange(of: block.plan) { value in
            if value == "pause" { binding.wrappedValue.mode = "timed" }
        }.padding(14).background(RoundedRectangle(cornerRadius: 12).fill(Color(nsColor: .textBackgroundColor)))
            .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(current ? Color.green.opacity(0.65) : Color.primary.opacity(0.12), lineWidth: current ? 2 : 1))

    }
}

private struct PlannerBlockDrop: DropDelegate {
    let target: String
    @Binding var blocks: [PlannerBlock]
    @Binding var dragging: String?
    @Binding var dirty: Bool
    let enabled: Bool
    func validateDrop(info: DropInfo) -> Bool { enabled && dragging != nil }
    func dropEntered(info: DropInfo) {
        guard enabled, let dragging = dragging, dragging != target,
              let from = blocks.firstIndex(where: { $0.id == dragging }), let to = blocks.firstIndex(where: { $0.id == target }) else { return }
        withAnimation { blocks.move(fromOffsets: IndexSet(integer: from), toOffset: to > from ? to + 1 : to) }
        dirty = true
    }
    func dropUpdated(info: DropInfo) -> DropProposal? { DropProposal(operation: .move) }
    func performDrop(info: DropInfo) -> Bool { dragging = nil; return enabled }
}

private struct PlannerDurationControl: View {
    @Binding var minutes: Int
    @State private var text = ""
    @Environment(\.isEnabled) private var enabled
    var body: some View {
        HStack(spacing: 8) {
            TextField("Minutes", text: $text)
                .textFieldStyle(.plain).multilineTextAlignment(.center)
                .font(.system(size: 13, design: .monospaced))
                .padding(.vertical, 7).frame(width: 58)
                .background(Color.primary.opacity(0.045), in: RoundedRectangle(cornerRadius: 3))
                .overlay(RoundedRectangle(cornerRadius: 3).strokeBorder(Color.primary.opacity(0.22)))
                .accessibilityLabel("Duration in minutes")
                .onChange(of: text) { value in
                    if let number = Int(value), number >= 0 { minutes = number }
                }
                .onSubmit { text = String(minutes) }
            Text("min").font(.caption).foregroundStyle(.secondary)
            GeometryReader { geometry in
                let start: CGFloat = 8
                let end = max(start + 1, geometry.size.width - 30)
                let position = minutes > 120 ? geometry.size.width - 17 : start + CGFloat(minutes) / 120 * (end-start)
                ZStack(alignment: .leading) {
                    Rectangle().fill(Color.secondary.opacity(0.35)).frame(height: 2)
                        .padding(.leading, start).padding(.trailing, 7)
                    Circle().strokeBorder(Color.secondary, lineWidth: 1).frame(width: 6, height: 6).offset(x: start-3)
                    Circle().strokeBorder(Color.secondary, lineWidth: 1).frame(width: 6, height: 6).offset(x: end-3)
                    Text("+").font(.system(size: 13, weight: .medium)).position(x: geometry.size.width-4, y: geometry.size.height/2)
                    Circle().fill(enabled ? Color.accentColor : Color.secondary).frame(width: 13, height: 13).offset(x: position-6.5)
                }
                .contentShape(Rectangle())
                .gesture(DragGesture(minimumDistance: 0).onChanged { value in
                    guard enabled else { return }
                    minutes = Int((max(0, min(1, (value.location.x-start)/(end-start))) * 120).rounded())
                })
            }.frame(minWidth: 100, idealWidth: 190, maxWidth: 260).frame(height: 30)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel("Duration slider, zero to 120 minutes")
                .accessibilityValue(minutes > 120 ? "\(minutes) minutes, above slider range" : "\(minutes) minutes")
                .accessibilityAdjustableAction { direction in
                    guard enabled else { return }
                    switch direction {
                    case .increment: minutes = min(120, minutes >= 120 ? 120 : minutes + 1)
                    case .decrement: minutes = max(0, min(120, minutes) - 1)
                    @unknown default: break
                    }
                }
                .help("Slider: 0–120 minutes. Type a larger number in the box to use the + range. Zero advances without starting new work.")
        }
        .onAppear { text = String(minutes) }
        .onChange(of: minutes) { text = String($0) }
    }
}
