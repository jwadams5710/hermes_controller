import sys,unittest,signal
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from memory_policy import MemoryPolicy,ProcessThrottle,admission_delay
from settings import validate,DEFAULTS
class MemoryPolicyTests(unittest.TestCase):
 def test_all_thresholds(self):
  # 24 GB total, 4 GB reserve: 20 GB budget; 17/18/19/20 GB used.
  for free,level in [(8,'normal'),(7,'optimal'),(6,'watch'),(5,'slight'),(4.6,'medium'),(4.2,'heavy'),(4,'extreme')]:
   self.assertEqual(MemoryPolicy().evaluate(24e9,free*1e9,4e9,0)['level'],level)
 def test_optimal_and_watch_do_not_slow_processes(self):
  for free in [7e9,6e9,5.1e9]:self.assertEqual(MemoryPolicy().evaluate(24e9,free,4e9,0)['duty'],1)
 def test_floor_is_immediate_and_independent_of_reserve(self):
  for reserve in [2e9,4e9,8e9]:self.assertTrue(MemoryPolicy().evaluate(24e9,2e9,reserve,0)['stop'])
 def test_freeze_evaluation_and_recovery_margin(self):
  p=MemoryPolicy();self.assertEqual(p.evaluate(24e9,3.9e9,4e9,0)['level'],'frozen')
  self.assertFalse(p.evaluate(24e9,4.1e9,4e9,9)['stop'])
  self.assertTrue(p.evaluate(24e9,4.1e9,4e9,10)['stop'])
  self.assertEqual(p.evaluate(24e9,4.6e9,4e9,11)['level'],'frozen')
  self.assertEqual(p.evaluate(24e9,4.6e9,4e9,16)['level'],'recovering')
 def test_reserve_settings_validation_and_migration(self):
  self.assertEqual(validate({'version':1,'normal_minutes':10,'pitch_minutes':30})['free_ram_gb'],4)
  for value in [1,9,17,True,2.5]:
   with self.assertRaises(ValueError):validate({**DEFAULTS,'free_ram_gb':value})
 def test_pid_reuse_never_resumed(self):
  identities={123:10};sent=[];t=ProcessThrottle(identities.get,lambda p,s:sent.append((p,s)))
  t.freeze({123:10,124:None});self.assertEqual(sent,[(123,signal.SIGSTOP)])
  identities[123]=11;t.resume();self.assertEqual(len(sent),1)
 def test_owned_process_is_resumed_for_cleanup(self):
  sent=[];t=ProcessThrottle(lambda _:10,lambda p,s:sent.append(s));t.freeze({123:10});t.resume()
  self.assertEqual(sent,[signal.SIGSTOP,signal.SIGCONT]);self.assertFalse(t.suspended)

class RecoveryPacingTests(unittest.TestCase):
 def test_transient_recovery_does_not_restart(self):
  p=MemoryPolicy();p.evaluate(24e9,3.9e9,4e9,0)
  self.assertEqual(p.evaluate(24e9,8e9,4e9,1)['duty'],0)
  p.evaluate(24e9,3.9e9,4e9,3)
  self.assertTrue(p.evaluate(24e9,8e9,4e9,10)['stop'])
 def test_sustained_recovery_ramps_then_full_speed(self):
  p=MemoryPolicy();p.evaluate(24e9,3.9e9,4e9,0);p.evaluate(24e9,8e9,4e9,1)
  for t,duty in [(6,.3),(16,.6),(26,.85),(36,1)]:
   self.assertEqual(p.evaluate(24e9,8e9,4e9,t)['duty'],duty)
 def test_procedure_delays(self):
  self.assertEqual([admission_delay(x) for x in ['optimal','watch','slight','medium','heavy','extreme']],[0,0,2,5,10,20])
  self.assertIsNone(admission_delay('frozen'))
