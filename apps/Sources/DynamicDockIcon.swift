import AppKit
import IOKit
import Darwin

struct SystemIconMetrics {
    let ram: Double?
    let gpu: Double?
    // Resident anonymous app memory less purgeable pages, plus wired and compressed memory.
    // This is system-wide physical use, not the AI process budget.
    static func read() -> SystemIconMetrics {
        var vm = vm_statistics64()
        var count = mach_msg_type_number_t(MemoryLayout<vm_statistics64>.size / MemoryLayout<integer_t>.size)
        let host = mach_host_self()
        defer { mach_port_deallocate(mach_task_self_, host) }
        let result = withUnsafeMutablePointer(to: &vm) { pointer in
            pointer.withMemoryRebound(to: integer_t.self, capacity: Int(count)) {
                host_statistics64(host, HOST_VM_INFO64, $0, &count)
            }
        }
        let total = Double(ProcessInfo.processInfo.physicalMemory)
        let used = (max(0, Double(vm.internal_page_count) - Double(vm.purgeable_count)) + Double(vm.wire_count) + Double(vm.compressor_page_count)) * Double(vm_kernel_page_size)
        let ram = result == KERN_SUCCESS && total > 0 ? min(1, max(0, used / total)) : nil
        var iterator: io_iterator_t = 0
        var gpu: Double? = nil
        // The observed Apple Silicon driver provides this device-wide percentage.
        // Driver keys can disappear in future OS releases: nil is deliberately unknown.
        if IOServiceGetMatchingServices(kIOMainPortDefault, IOServiceMatching("AGXAccelerator"), &iterator) == KERN_SUCCESS {
            defer { IOObjectRelease(iterator) }
            while true {
                let device = IOIteratorNext(iterator)
                if device == 0 { break }
                if let stats = IORegistryEntryCreateCFProperty(device, "PerformanceStatistics" as CFString, kCFAllocatorDefault, 0)?.takeRetainedValue() as? [String: Any],
                   let value = stats["Device Utilization %"] as? NSNumber {
                    let percent = value.doubleValue
                    if percent.isFinite && percent >= 0 && percent <= 100 { gpu = max(gpu ?? 0, percent / 100) }
                }
                IOObjectRelease(device)
            }
        }
        return SystemIconMetrics(ram: ram, gpu: gpu)
    }
}

final class DynamicDockIcon {
    private var timer: Timer?
    private(set) var refreshCount = 0
    func start(status: @escaping () -> String) {
        timer?.invalidate()
        refresh(status: status())
        timer = Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in self?.refresh(status: status()) }
        timer?.tolerance = 0.25
    }
    private func refresh(status: String) {
        NSApp.applicationIconImage = Self.render(SystemIconMetrics.read(), status: status, mark: Bundle.main.object(forInfoDictionaryKey: "HermesIconMark") as? String ?? "t")
        refreshCount += 1
    }
    deinit { timer?.invalidate() }

    static func render(_ metrics: SystemIconMetrics, status: String, isStatic: Bool = false, mark: String = "t") -> NSImage {
        let image = NSImage(size: NSSize(width: 256, height: 256))
        image.lockFocus()
        defer { image.unlockFocus() }
        let blue = NSColor(calibratedRed: 0.12, green: 0.67, blue: 0.96, alpha: 1)
        let shell = NSBezierPath(roundedRect: NSRect(x: 12, y: 12, width: 232, height: 232), xRadius: 46, yRadius: 46)
        NSGradient(starting: NSColor(white: 0.22, alpha: 1), ending: NSColor(white: 0.085, alpha: 1))!.draw(in: shell, angle: -65)
        NSColor(white: 0.50, alpha: 0.55).setStroke(); shell.lineWidth = 1.2; shell.stroke()
        func trace(_ points: [NSPoint]) {
            guard let first = points.first else { return }
            let path = NSBezierPath(); path.move(to: first)
            for point in points.dropFirst() { path.line(to: point) }
            path.lineWidth = 0.9; NSColor(white: 0.56, alpha: 0.65).setStroke(); path.stroke()
        }
        // Quiet circuit traces stay outside the meter wells.
        trace([.init(x:24,y:153),.init(x:29,y:158),.init(x:29,y:205),.init(x:61,y:237),.init(x:98,y:237),.init(x:115,y:221),.init(x:188,y:221),.init(x:211,y:198),.init(x:231,y:198)])
        trace([.init(x:39,y:177),.init(x:39,y:134),.init(x:23,y:118),.init(x:23,y:72),.init(x:53,y:42),.init(x:53,y:28)])
        trace([.init(x:218,y:182),.init(x:218,y:127),.init(x:231,y:114),.init(x:231,y:52),.init(x:208,y:29),.init(x:179,y:29)])
        trace([.init(x:224,y:99),.init(x:224,y:58),.init(x:202,y:36),.init(x:185,y:36)])
        for point in [NSPoint(x:39,y:177),.init(x:218,y:182),.init(x:224,y:99),.init(x:53,y:28),.init(x:231,y:198)] {
            NSColor(white: 0.67, alpha: 0.8).setFill()
            NSBezierPath(ovalIn: NSRect(x:point.x-1.8,y:point.y-1.8,width:3.6,height:3.6)).fill()
        }
        blue.setFill()
        NSBezierPath(roundedRect: NSRect(x: 91, y: 128, width: 74, height: 3), xRadius: 1.5, yRadius: 1.5).fill()
        func column(_ x: CGFloat, _ value: Double?) {
            let well = NSBezierPath(roundedRect: NSRect(x:x,y:59,width:45,height:153),xRadius:7,yRadius:7)
            NSColor(white:0.055,alpha:1).setFill();well.fill()
            NSColor(white:0.56,alpha:0.65).setStroke();well.lineWidth=1;well.stroke()
            for i in 0..<8 {
                let segment = NSRect(x:x+5,y:65+CGFloat(i)*18,width:35,height:14)
                let path = NSBezierPath(roundedRect:segment,xRadius:2,yRadius:2)
                NSColor(white:0.30,alpha:1).setFill();path.fill()
                if let value = value, value.isFinite {
                    let height = max(0,min(segment.height, CGFloat(min(1,max(0,value)))*140-CGFloat(i)*18))
                    if height>0 {
                        NSGraphicsContext.saveGraphicsState();path.addClip()
                        NSBezierPath(rect:NSRect(x:segment.minX,y:segment.minY,width:segment.width,height:height)).addClip()
                        NSGradient(starting:blue,ending:NSColor(calibratedRed:0.15,green:0.79,blue:0.98,alpha:1))!.draw(in:segment,angle:90)
                        NSGraphicsContext.restoreGraphicsState()
                    }
                }
            }
            if value == nil || value?.isFinite == false {
                ("?" as NSString).draw(at:NSPoint(x:x+14,y:124),withAttributes:[.font:NSFont.boldSystemFont(ofSize:24),.foregroundColor:NSColor.lightGray])
            }
        }
        column(57,isStatic ? 0.72 : metrics.ram)
        column(154,isStatic ? 0.38 : metrics.gpu)
        if ["t", "2"].contains(mark) {
            let label = mark as NSString
            let attributes: [NSAttributedString.Key: Any] = [
                .font: NSFont.monospacedSystemFont(ofSize: 44, weight: .semibold),
                .foregroundColor: NSColor(calibratedRed: 0.46, green: 0.80, blue: 0.98, alpha: 1),
            ]
            let size = label.size(withAttributes: attributes)
            label.draw(at: NSPoint(x: (256 - size.width) / 2, y: 58), withAttributes: attributes)
        }
        // Four blue dots identify this icon generation; telemetry is in the H columns.
        for i in 0..<4 {
            blue.setFill()
            NSBezierPath(ovalIn:NSRect(x:91+CGFloat(i)*21,y:31,width:9,height:9)).fill()
        }
        return image
    }
}
