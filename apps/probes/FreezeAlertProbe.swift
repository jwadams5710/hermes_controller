import Foundation
@main struct FreezeAlertProbe {
 static func main() {
  let start=Date(timeIntervalSince1970:1000)
  let record:[String:Any] = ["time":"2026-11-04T23:59:00.000Z","reason":"memory frozen: Free RAM below selected reserve"]
  let alert=MemoryNotificationIncident.eligible(record:record,startedAt:start,lastDelivered:nil)
  precondition(alert?.title=="FROZEN, NEEDS ATTENTION")
  precondition(MemoryNotificationIncident.eligible(record:record,startedAt:start,lastDelivered:alert?.id)==nil)
  precondition(MemoryNotificationIncident.eligible(record:record,startedAt:Date(timeIntervalSince1970:2000000000),lastDelivered:nil)==nil)
  print("Freeze title, duplicate suppression and stale-event checks passed")
 }
}
