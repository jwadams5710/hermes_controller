import errno
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import urllib.error
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from services import Services

class ShutdownProofTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.s=Services(self.tmp.name)
        self.s.run=lambda *_args,**_kw:'';self.s.alive=lambda:False
    def tearDown(self):self.tmp.cleanup()
    def test_timeout_is_not_proof_that_model_is_unloaded(self):
        with patch('services.urllib.request.urlopen',side_effect=urllib.error.URLError(TimeoutError('timed out'))):
            with self.assertRaises(RuntimeError):self.s.shutdown()
    def test_connection_refused_confirms_no_service_on_model_port(self):
        with patch('services.urllib.request.urlopen',side_effect=urllib.error.URLError(ConnectionRefusedError(errno.ECONNREFUSED,'refused'))):self.s.shutdown()

if __name__=='__main__':unittest.main()
