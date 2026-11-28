import Foundation
@main
struct EmergencyStopHarness {
    static func main() {
        let root = URL(fileURLWithPath: CommandLine.arguments[1])
        let runtime = CommandLine.arguments.count > 2 ? URL(fileURLWithPath: CommandLine.arguments[2]) : root.appendingPathComponent("runtime")
        let hermes = CommandLine.arguments.count > 3 ? URL(fileURLWithPath: CommandLine.arguments[3]) : root.appendingPathComponent("hermes")
        print(EmergencyStop.run(home: root.appendingPathComponent("control"), runtime: runtime, hermesHome: hermes))
    }
}
