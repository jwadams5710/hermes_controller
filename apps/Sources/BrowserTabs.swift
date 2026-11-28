import SwiftUI

/// Browser-like shoulders join the selected tab to the content edge.
private struct BrowserTabShape: Shape {
    func path(in rect: CGRect) -> Path {
        let r: CGFloat = 12
        var p = Path()
        p.move(to: CGPoint(x: 0, y: rect.maxY))
        p.addQuadCurve(to: CGPoint(x: r, y: rect.maxY-r), control: CGPoint(x: r, y: rect.maxY))
        p.addLine(to: CGPoint(x: r, y: r))
        p.addQuadCurve(to: CGPoint(x: 2*r, y: 0), control: CGPoint(x: r, y: 0))
        p.addLine(to: CGPoint(x: rect.maxX-2*r, y: 0))
        p.addQuadCurve(to: CGPoint(x: rect.maxX-r, y: r), control: CGPoint(x: rect.maxX-r, y: 0))
        p.addLine(to: CGPoint(x: rect.maxX-r, y: rect.maxY-r))
        p.addQuadCurve(to: CGPoint(x: rect.maxX, y: rect.maxY), control: CGPoint(x: rect.maxX-r, y: rect.maxY))
        p.closeSubpath()
        return p
    }
}

struct BrowserTabStrip: View {
    @Binding var selection: String
    @Environment(\.accessibilityReduceMotion) private var reduceMotion
    @State private var hovered: String?
    private let tabs = ["Monitor", "Planner"]
    var body: some View {
        HStack(spacing: -6) {
            ForEach(tabs, id: \.self) { tab in
                Button {
                    withAnimation(reduceMotion ? nil : .easeInOut(duration: 0.20)) { selection = tab }
                } label: {
                    Label(tab, systemImage: tab == "Monitor" ? "waveform.path.ecg" : "square.stack.3d.up")
                        .font(.system(size: 13, weight: selection == tab ? .semibold : .medium))
                        .foregroundStyle(selection == tab ? Color.primary : Color.secondary)
                        .frame(width: 148, height: 40)
                        .background {
                            BrowserTabShape()
                                .fill(Color.primary.opacity(selection == tab ? 0.075 : hovered == tab ? 0.035 : 0))
                        }
                        .clipped()
                        .contentShape(BrowserTabShape())
                }
                .buttonStyle(.plain)
                .modifier(TabFocusAppearance())
                .accessibilityAddTraits(selection == tab ? [.isSelected] : [])
                .accessibilityLabel(tab + " tab")
                .onHover { hovered = $0 ? tab : nil }
                .zIndex(selection == tab ? 1 : 0)
            }
        }
        .padding(.horizontal, 4).padding(.top, 4).padding(.bottom, 1)
        .clipped()


        .animation(reduceMotion ? nil : .easeOut(duration: 0.12), value: hovered)
    }
}

@MainActor
final class HermesTitlebarLabel: NSTitlebarAccessoryViewController {
    override func loadView() {
        let label = NSHostingView(rootView:
            HStack(spacing: 10) {
                Rectangle().fill(Color.primary.opacity(0.14)).frame(width: 1, height: 17)
                Image(systemName: "folder").font(.system(size: 15))
                Text("Hermes Control 3").font(.system(size: 14, weight: .medium))
            }.padding(.leading, 14).padding(.trailing, 16)
        )
        label.frame = NSRect(x: 0, y: 0, width: 205, height: 28)
        view = label
    }
    override init(nibName nibNameOrNil: NSNib.Name?, bundle nibBundleOrNil: Bundle?) {
        super.init(nibName: nibNameOrNil, bundle: nibBundleOrNil)
        layoutAttribute = .left
    }
    convenience init() { self.init(nibName: nil, bundle: nil) }
    required init?(coder: NSCoder) { super.init(coder: coder) }
}

private struct TabFocusAppearance: ViewModifier {
    @ViewBuilder func body(content: Content) -> some View {
        if #available(macOS 14.0, *) {
            content.focusEffectDisabled()
        } else {
            content.focusable(false)
        }
    }
}
