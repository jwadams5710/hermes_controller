import Foundation

enum WorkerStageStatus {
    static func word(stage: String, activity: String, jobID: String?, control: String) -> String {
        switch control {
        case "Unavailable": return "Unavailable"
        case "Stopped", "Safe to close", "Plan complete": return "Stopped"
        case "Paused": return "Paused"
        case "Pausing": return "Pausing"
        case "Shutting down": return "Stopping"
        case "Needs attention", "Recovery needed": return "Attention"
        case "Starting", "Resuming": return "Starting"
        default: break
        }
        let activity = activity.lowercased()
        if activity.contains("queued") || activity.contains("no assignment") || activity.contains("checkpoint saved") || jobID == nil { return "Waiting" }
        if activity.contains("returned") || activity.contains("verifying") { return "Validating" }
        if activity.contains("web_search") || activity.contains("web_extract") { return "Researching" }
        let stage = stage.lowercased()
        if stage.contains("making it possible") { return "Planning" }
        if stage.contains("combining") { return "Planning" }
        if stage.contains("brainstorm") { return "Brainstorming" }
        if stage.contains("screen") { return "Screening" }
        if stage.contains("viability") || stage.contains("research") { return "Researching" }
        if stage.contains("critic") || stage.contains("final review") { return "Vetting" }
        if stage.contains("revis") { return "Revising" }
        if stage.contains("pitch") { return "Writing" }
        return "Working"
    }
}
