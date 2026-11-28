import AppKit

enum ControllerWindowLayout: String, CaseIterable, Identifiable {
    case left = "Left Half"
    case right = "Right Half"
    case top = "Top Half"
    case bottom = "Bottom Half"
    case regular = "Regular Window"

    var id: Self { self }

    static let minimumWindow = NSSize(width: 900, height: 620)
    static let regularWindow = NSSize(width: 1000, height: 680)
    static let minimumContent = NSSize(width: 900, height: 590)

    func frame(in visible: NSRect) -> NSRect {
        let halfWidth = floor(visible.width / 2)
        let halfHeight = floor(visible.height / 2)
        switch self {
        case .left:
            return NSRect(x: visible.minX, y: visible.minY, width: halfWidth, height: visible.height)
        case .right:
            return NSRect(x: visible.minX + halfWidth, y: visible.minY,
                          width: visible.width - halfWidth, height: visible.height)
        case .top:
            return NSRect(x: visible.minX, y: visible.minY + halfHeight,
                          width: visible.width, height: visible.height - halfHeight)
        case .bottom:
            return NSRect(x: visible.minX, y: visible.minY, width: visible.width, height: halfHeight)
        case .regular:
            let width = min(Self.regularWindow.width, visible.width)
            let height = min(Self.regularWindow.height, visible.height)
            return NSRect(x: visible.midX - width / 2, y: visible.midY - height / 2,
                          width: width, height: height)
        }
    }

    static func contentScale(for size: NSSize) -> CGFloat {
        min(1, size.width / minimumContent.width, size.height / minimumContent.height)
    }
}
