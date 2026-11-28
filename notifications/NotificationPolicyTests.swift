import Foundation
@main struct NotificationPolicyTests {
    static func main() {
        let started = Date(timeIntervalSince1970: 1000)
        let formatter = ISO8601DateFormatter()
        let id = formatter.string(from: Date(timeIntervalSince1970: 1010))
        let resource: [String: Any] = ["time": id, "reason": "resource ceiling: memory reserve crossed"]
        let incident = MemoryNotificationIncident.eligible(record: resource, startedAt: started, lastDelivered: nil)
        precondition(incident != nil)
        precondition(!incident!.body.contains("Your progress is saved"))
        precondition(MemoryNotificationIncident.eligible(record: resource, startedAt: started, lastDelivered: id) == nil)
        precondition(MemoryNotificationIncident.eligible(record: resource, startedAt: Date(timeIntervalSince1970: 1020), lastDelivered: nil) == nil)
        for reason in ["operator stop", "requested deadline", "gateway exited"] {
            precondition(MemoryNotificationIncident.eligible(record: ["time": id, "reason": reason], startedAt: started, lastDelivered: nil) == nil)
        }
        precondition(MemoryNotificationIncident.eligible(record: ["time": id, "reason": "Memory monitoring unavailable for three checks"], startedAt: started, lastDelivered: nil) != nil)
        precondition(MemoryNotificationIncident.eligible(record: ["time": "invalid", "reason": "resource ceiling:"], startedAt: started, lastDelivered: nil) == nil)
        precondition(MemoryNotificationIncident.eligible(record: [:], startedAt: started, lastDelivered: nil) == nil)
        print("PASS: new resource/monitor incidents alert; repeats, historical events, manual stops, deadlines, and malformed records do not.")
    }
}
