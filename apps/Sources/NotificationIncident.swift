import Foundation

struct MemoryNotificationIncident {
    let id: String
    let title: String
    let body: String

    static func eligible(record: [String: Any], startedAt: Date, lastDelivered: String?) -> MemoryNotificationIncident? {
        guard let id = record["time"] as? String, id != lastDelivered,
              let reason = record["reason"] as? String else { return nil }
        let formatter = ISO8601DateFormatter()
        formatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let timestamp = formatter.date(from: id) ?? ISO8601DateFormatter().date(from: id)
        guard let timestamp = timestamp, timestamp >= startedAt else { return nil }
        if reason.lowercased().hasPrefix("memory frozen:") {
            return MemoryNotificationIncident(id: id, title: "FROZEN, NEEDS ATTENTION", body: reason + " This is the trigger-time reading; live headroom may have recovered. Work resumes gradually after sustained recovery, or shuts down if recovery fails.")
        }
        if reason.lowercased().hasPrefix("resource ceiling:") {
            let raw = String(reason.dropFirst("resource ceiling:".count)).trimmingCharacters(in: .whitespacesAndNewlines)
            let row = (try? JSONSerialization.jsonObject(with: Data(raw.utf8))) as? [String: Any] ?? [:]
            let triggers = row["stop_triggers"] as? [String] ?? []
            let limits = row["thresholds"] as? [String: Any] ?? [:]
            let free = (row["available_bytes"] as? NSNumber)?.doubleValue ?? 0
            let reserve = (limits["minimum_headroom_bytes"] as? NSNumber)?.doubleValue ?? 0
            let ai = (row["ai_physical_footprint_bytes"] as? NSNumber)?.doubleValue ?? 0
            let descriptions = ["headroom_emergency_floor": "emergency free-RAM floor", "reserve_not_recovered_after_evaluation": "selected free-RAM reserve did not recover", "ai_soft_ceiling_exceeded": "AI memory limit", "ai_hard_above_20gb": "20 GB AI hard limit", "pressure_below_20pct": "system memory pressure"]
            let cause = triggers.map { descriptions[$0] ?? $0 }.joined(separator: "; ")
            let numbers = free > 0 ? String(format: " At stop: %.2f GB free; %.2f GB reserve; %.2f GB measured AI.", free / 1e9, reserve / 1e9, ai / 1e9) : ""
            return MemoryNotificationIncident(id: id, title: "Hermes needs your attention", body: "Memory protection stopped AI" + (cause.isEmpty ? "." : ": " + cause + ".") + numbers + " Live headroom may be higher after stopping. Saved checkpoints are retained.")
        }
        if reason.lowercased().hasPrefix("memory monitoring unavailable") {
            return MemoryNotificationIncident(id: id, title: "Hermes memory monitoring stopped", body: "Local AI stopped because its memory monitor could not verify safe operation. Open Hermes Control to review the problem before continuing.")
        }
        return nil
    }
}
