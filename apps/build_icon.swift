import AppKit
let folder = URL(fileURLWithPath: CommandLine.arguments[1])
try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
for (name, size) in [("icon_16x16",16),("icon_16x16@2x",32),("icon_32x32",32),("icon_32x32@2x",64),("icon_128x128",128),("icon_128x128@2x",256),("icon_256x256",256),("icon_256x256@2x",512),("icon_512x512",512),("icon_512x512@2x",1024)] {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    NSGraphicsContext.current!.cgContext.scaleBy(x: CGFloat(size)/1024, y: CGFloat(size)/1024)
    let rect = NSRect(x: 65, y: 65, width: 894, height: 894)
    let path = NSBezierPath(roundedRect: rect, xRadius: 196, yRadius: 196)
    NSGradient(starting: NSColor(calibratedRed: 0.10, green: 0.39, blue: 0.36, alpha: 1), ending: NSColor(calibratedRed: 0.08, green: 0.22, blue: 0.29, alpha: 1))!.draw(in: path, angle: -40)
    let attributes: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: 570, weight: .medium), .foregroundColor: NSColor.white]
    let text = "H" as NSString
    let textSize = text.size(withAttributes: attributes)
    text.draw(at: NSPoint(x: (1024-textSize.width)/2, y: 240), withAttributes: attributes)
    for x: CGFloat in [429, 559] {
        NSColor(calibratedRed: 0.55, green: 0.88, blue: 0.73, alpha: 1).setFill()
        NSBezierPath(ovalIn: NSRect(x: x, y: 190, width: 44, height: 44)).fill()
    }
    NSGraphicsContext.restoreGraphicsState()
    try rep.representation(using: .png, properties: [:])!.write(to: folder.appendingPathComponent(name+".png"))
}
