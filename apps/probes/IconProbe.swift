import AppKit
@main struct IconProbe {
 static func main() throws {
  _ = NSApplication.shared
  let dir = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
  try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
  func png(_ image: NSImage, _ size: Int, _ path: URL) throws {
   let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
   NSGraphicsContext.saveGraphicsState(); NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
   image.draw(in: NSRect(x: 0,y: 0,width: size,height: size));NSGraphicsContext.restoreGraphicsState()
   try rep.representation(using: .png, properties: [:])!.write(to: path)
  }
  let metrics = SystemIconMetrics.read()
  guard let ram=metrics.ram, let gpu=metrics.gpu, (0...1).contains(ram), (0...1).contains(gpu) else { fatalError("System metrics unavailable") }
  print("System RAM \(ram*100)% GPU \(gpu*100)%")
  try png(DynamicDockIcon.render(metrics,status:"Stopped"),512,dir.appendingPathComponent("live-icon.png"))
  try png(DynamicDockIcon.render(.init(ram:nil,gpu:nil),status:"Needs attention"),512,dir.appendingPathComponent("unknown-icon.png"))
  let staticImage=DynamicDockIcon.render(.init(ram:nil,gpu:nil),status:"Stopped",isStatic:true)
  let set=dir.appendingPathComponent("Hermes.iconset",isDirectory:true);try FileManager.default.createDirectory(at:set,withIntermediateDirectories:true)
  for size in [16,32,128,256,512] {
   try png(staticImage,size,set.appendingPathComponent("icon_\(size)x\(size).png"))
   try png(staticImage,size*2,set.appendingPathComponent("icon_\(size)x\(size)@2x.png"))
  }
  let live=DynamicDockIcon();live.start { "Stopped" }
  RunLoop.current.run(until:Date().addingTimeInterval(5.5))
  precondition(live.refreshCount >= 2,"Five-second refresh did not fire")
  print("Five-second icon refresh confirmed")
  let start=Date();for _ in 0..<100 { _=SystemIconMetrics.read() };print("100 metric samples seconds",Date().timeIntervalSince(start))
 }
}
