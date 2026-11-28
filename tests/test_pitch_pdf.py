import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from pitch_pdf import render_pitch,extract_pdf,HANDOFF_SECTIONS,BUNDLED_PYTHON

SUMMARY={'concept':'A test-only infrastructure specification. No business proposal is being made.','customer':'A test reader checking that all content is preserved.','economics':'Unverified estimates; zero costs or earnings are asserted.','autonomy':'Unmeasured. Human approval is required.','pilot':'Render the document, inspect each page and confirm readable text.','decision':'Do not launch. This is a PDF layout fixture.'}
def sections():return [{'title':title,'body':(f'Acceptance fixture for {title}. Preserve exact facts, source URLs and approval requirements. Use a bounded local test; check expected output, document failure handling, and stop when approval is absent.\n\nSource: https://example.com/verification-only\n')*5} for title in HANDOFF_SECTIONS]

class PitchPDFTests(unittest.TestCase):
    def test_cover_and_handoff_text_are_preserved_on_separate_pages(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'test.pdf';render_pitch(p,'PDF infrastructure validation',SUMMARY,sections())
            self.assertTrue(p.read_bytes().startswith(b'%PDF-'))
            text=extract_pdf(p)
            self.assertIn('OWNER-REVIEW PRESENTATION',text);self.assertIn('Operations and Recovery',text)
            code='from pypdf import PdfReader;import json,sys;r=PdfReader(sys.argv[1]);print(json.dumps([p.extract_text() for p in r.pages]))'
            pages=json.loads(subprocess.check_output([str(BUNDLED_PYTHON),'-c',code,str(p)],text=True))
            self.assertGreater(len(pages),2)
            self.assertIn('RECOMMENDATION / OPEN QUESTIONS',pages[0])
            self.assertNotIn('Implementation handoff',pages[0]);self.assertIn('Implementation handoff',pages[1])
    def test_oversized_cover_refuses_without_replacing_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'test.pdf';p.write_bytes(b'old')
            invalid=dict(SUMMARY);invalid['concept']='x'*401
            with self.assertRaises(ValueError):render_pitch(p,'Test',invalid,sections())
            self.assertEqual(p.read_bytes(),b'old')
    def test_cover_overflow_within_character_limit_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'test.pdf';p.write_bytes(b'old')
            invalid=dict(SUMMARY);invalid['concept']='line\n'*70
            with self.assertRaisesRegex((ValueError,RuntimeError),'exceeds one page'):render_pitch(p,'Test',invalid,sections())
            self.assertEqual(p.read_bytes(),b'old')
    def test_failed_runtime_is_actionable_and_preserves_output(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'test.pdf';p.write_bytes(b'old')
            with patch('pitch_pdf.importlib.util.find_spec',return_value=None),patch('pitch_pdf.BUNDLED_PYTHON',Path(directory)/'missing'):
                with self.assertRaisesRegex(RuntimeError,'PDF runtime unavailable'):render_pitch(p,'Test',SUMMARY,sections())
            self.assertEqual(p.read_bytes(),b'old')
    def test_missing_attachment_rejected(self):
        with self.assertRaisesRegex(ValueError,'missing'):extract_pdf('/private/tmp/nonexistent-hermes-fixture.pdf')

if __name__=='__main__':unittest.main()
