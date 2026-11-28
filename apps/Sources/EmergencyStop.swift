import Foundation
import Darwin

@_silgen_name("proc_pid_rusage")
private func hc_rusage(_ pid: Int32, _ flavor: Int32, _ buffer: UnsafeMutableRawPointer) -> Int32
@_silgen_name("proc_listchildpids")
private func hc_children(_ pid: Int32, _ buffer: UnsafeMutableRawPointer, _ size: Int32) -> Int32

// No Python, model request, shell, gateway RPC, or graceful-shutdown dependency.
// Only recorded process identities and their captured descendants are eligible.
enum EmergencyStop {
    static func birth(_ pid: Int32) -> UInt64? {
        guard pid > 1 else { return nil }
        var bytes = [UInt8](repeating: 0, count: 512)
        let rc = bytes.withUnsafeMutableBytes { hc_rusage(pid, 2, $0.baseAddress!) }
        guard rc == 0 else { return nil }
        return (0..<8).reduce(UInt64(0)) { $0 | (UInt64(bytes[80 + $1]) << ($1 * 8)) }
    }
    static func read(_ url: URL) -> [String: Any] {
        guard let size = try? url.resourceValues(forKeys: [.fileSizeKey]).fileSize,
              size < 2_000_000, let data = try? Data(contentsOf: url),
              let value = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return [:] }
        return value
    }
    static func run(home: URL, runtime: URL, hermesHome: URL) -> String {
        let fm = FileManager.default
        var failures = [String]()
        let payload: [String: Any] = ["reason": "Menu bar emergency stop", "engaged_at": ISO8601DateFormatter().string(from: Date())]
        let data = (try? JSONSerialization.data(withJSONObject: payload)) ?? Data()
        for directory in [home, hermesHome] {
            do { try fm.createDirectory(at: directory, withIntermediateDirectories: true) }
            catch { failures.append("Cannot create stop record") }
        }
        for url in [home.appendingPathComponent("emergency-stop.json"), hermesHome.appendingPathComponent("ESTOP")] {
            do { try data.write(to: url, options: .atomic) }
            catch { failures.append("Cannot save stop lock") }
        }
        let server = read(runtime.appendingPathComponent("server.json"))
        let controller = read(home.appendingPathComponent("state.json"))
        var owned = [Int32: UInt64]()
        for (record, pidKey, birthKey) in [(server,"guard_pid","guard_birth"), (server,"pid","server_birth"), (server,"gateway_pid","gateway_birth"), (controller,"backend_pid","backend_birth")] {
            if let raw = record[pidKey] as? NSNumber, let expected = record[birthKey] as? NSNumber {
                let pid = raw.int32Value
                if pid > 1 && pid != getpid() && birth(pid) == expected.uint64Value { owned[pid] = expected.uint64Value }
            }
        }
        func signalOwned(_ pid: Int32, _ signal: Int32) {
            guard let expected = owned[pid], birth(pid) == expected else { return }
            if kill(pid, signal) != 0 && errno != ESRCH { failures.append("Cannot stop process \(pid)") }
        }
        // Freeze all roots first, preventing new assignments and runner restarts.
        for pid in owned.keys { signalOwned(pid, SIGSTOP) }
        var pending = Array(owned.keys)
        while let parent = pending.popLast() {
            var children = [Int32](repeating: 0, count: 4096)
            let count = children.withUnsafeMutableBytes { hc_children(parent, $0.baseAddress!, Int32($0.count)) }
            if count < 0 { failures.append("Cannot inspect process \(parent)"); continue }
            if count >= children.count { failures.append("Process tree exceeds stop capacity") }
            for child in children.prefix(max(0, min(Int(count), children.count))) where child > 1 && child != getpid() && owned[child] == nil {
                if let identity = birth(child) {
                    owned[child] = identity; signalOwned(child, SIGSTOP); pending.append(child)
                }
            }
        }
        // These signals do not wait for Python, the network, or the model to cooperate.
        for pid in owned.keys { signalOwned(pid, SIGKILL) }
        let commands = home.appendingPathComponent("commands")
        for url in (try? fm.contentsOfDirectory(at: commands, includingPropertiesForKeys: nil)) ?? [] where url.pathExtension == "json" { try? fm.removeItem(at: url) }
        let message = "Emergency stop sent to \(owned.count) managed AI processes. Current unsaved work may be lost. " + (failures.isEmpty ? "Use Safe Shutdown to verify cleanup before continuing." : failures.joined(separator: "; "))
        try? Data(message.utf8).write(to: home.appendingPathComponent("emergency-stop.log"), options: .atomic)
        return message
    }
}
