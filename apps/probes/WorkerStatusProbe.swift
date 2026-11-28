import Foundation
@main struct WorkerStatusProbe {
 static func main() {
  for (stage,expected) in [("Brainstorming","Brainstorming"),("Screening ideas","Screening"),("Checking viability","Researching"),("Primary criticism","Vetting"),("Independent final review","Vetting"),("Revising the plan","Revising"),("Preparing a pitch","Writing")] {
   precondition(WorkerStageStatus.word(stage:stage,activity:"Working",jobID:"test",control:"Running")==expected)
  }
  precondition(WorkerStageStatus.word(stage:"Primary criticism",activity:"Using web_search",jobID:"test",control:"Running")=="Researching")
  precondition(WorkerStageStatus.word(stage:"Brainstorming",activity:"Working",jobID:"test",control:"Paused")=="Paused")
  precondition(WorkerStageStatus.word(stage:"Brainstorming",activity:"Working",jobID:"test",control:"Stopped")=="Stopped")
  precondition(WorkerStageStatus.word(stage:"Checking viability",activity:"Queued",jobID:"test",control:"Running")=="Waiting")
  print("Stage, tool, pause, stop and queue status checks passed")
 }
}
