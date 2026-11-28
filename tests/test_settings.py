import json
from pathlib import Path
import sys,tempfile,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from settings import DEFAULTS,validate,load,seconds
class SettingsTests(unittest.TestCase):
    def test_bounds_and_non_integer_values(self):
        for bad in (0,1441,True,1.5,'60',None):
            with self.assertRaises(ValueError):validate({**DEFAULTS,'normal_minutes':bad})
        self.assertEqual(validate({**DEFAULTS,'normal_minutes':1440})['normal_minutes'],1440)
    def test_corrupt_settings_show_defaults_and_error(self):
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'settings.json';path.write_text('{broken')
            value,error=load(path);self.assertEqual(value,DEFAULTS);self.assertTrue(error)
    def test_pitch_and_custom_stage_limits_are_distinct(self):
        config={**DEFAULTS,'normal_minutes':45,'pitch_minutes':90}
        self.assertEqual(seconds(config,[{'stage':'custom'}]),2700)
        self.assertEqual(seconds(config,[{'stage':'pitch'}]),5400)

class SearchSettingsTests(unittest.TestCase):
    def test_existing_preferences_keep_timing_and_gain_default_search_limit(self):
        value=validate({'version':1,'normal_minutes':30,'pitch_minutes':60})
        self.assertEqual(value['normal_minutes'],30);self.assertEqual(value['pitch_minutes'],60);self.assertEqual(value['web_searches_per_stage'],5)
    def test_search_limit_range_and_type(self):
        for bad in (0,101,True,2.5,'10'):
            with self.assertRaises(ValueError):validate({**DEFAULTS,'web_searches_per_stage':bad})
        self.assertEqual(validate({**DEFAULTS,'web_searches_per_stage':100})['web_searches_per_stage'],100)
