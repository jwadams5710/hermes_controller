import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from runtime_profiles import select_profile,available_bytes
class RuntimeProfileTests(unittest.TestCase):
 def test_two_workers_keep_context_with_smaller_bursts(self):
  p=select_profile(2,13000000000,12)
  self.assertEqual(p['prompt_cache_mb'],256);self.assertEqual(p['parameters']['num_batch'],128)
  self.assertEqual(p['context_length'],65536);self.assertEqual(p['inference_streams'],1)
 def test_single_worker_uses_more_capacity_when_headroom_is_available(self):
  tight=select_profile(1,8000000000,12);normal=select_profile(1,13000000000,12);roomy=select_profile(1,19000000000,12)
  self.assertLess(tight['prompt_cache_mb'],normal['prompt_cache_mb']);self.assertLess(normal['prompt_cache_mb'],roomy['prompt_cache_mb'])
  self.assertEqual(roomy['prompt_cache_mb'],2048)
 def test_low_headroom_refuses_start(self):
  with self.assertRaises(ValueError):select_profile(2,3999999999)
 def test_memory_probe_parsing(self):
  self.assertEqual(available_bytes('Mach Virtual Memory Statistics: (page size of 16384 bytes)\nPages free: 10.\nPages inactive: 20.\nPages speculative: 5.\n'),35*16384)
