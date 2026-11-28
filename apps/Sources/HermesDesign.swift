import SwiftUI

extension View {
    func hermesSurface(padding: CGFloat = 12) -> some View {
        self.padding(padding)
            .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
            .overlay {
                RoundedRectangle(cornerRadius: 10)
                    .strokeBorder(Color.primary.opacity(0.10))
                    .allowsHitTesting(false)
            }
    }
}

struct HermesStatusLabel: View {
    let title: String
    let color: Color

    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(color).frame(width: 6, height: 6).accessibilityHidden(true)
            Text(title).font(.caption.weight(.semibold))
        }
    }
}

struct HermesMetric: View {
    let title: String
    let value: Double
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    private var reading: some View {
        Text(value.formatted(.number.precision(.fractionLength(1))) + " GB")
            .font(.system(.callout, design: .monospaced).weight(.semibold))
            .fixedSize()
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).font(.caption).foregroundStyle(.secondary)
            if #available(macOS 14.0, *), !reduceMotion {
                reading.contentTransition(.numericText(value: value))
                    .animation(.easeOut(duration: 0.20), value: value)
            } else {
                reading
            }
        }
        .accessibilityElement(children: .combine)
    }
}
