"""Run explicitly after building emergency-stop-test; uses disposable processes only."""
from pathlib import Path
import ctypes,json,os,subprocess,sys,tempfile,time,unittest
LIB=ctypes.CDLL('/usr/lib/libproc.dylib')
def birth(pid):
    b=ctypes.create_string_buffer(512)
    return int.from_bytes(b.raw[80:88],'little') if LIB.proc_pid_rusage(pid,2,ctypes.byref(b))==0 else None

class NativeEmergencyTests(unittest.TestCase):
    @unittest.skipUnless((Path(__file__).resolve().parents[1]/'build/emergency-stop-test').exists(),'Build the native emergency test harness first')
    def test_owned_tree_killed_and_unrelated_or_reused_pid_survives(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            for name in ('runtime','control','hermes','control/commands'):(root/name).mkdir(parents=True,exist_ok=True)
            child_pid=root/'child.pid'
            code='import subprocess,time,pathlib; p=subprocess.Popen(["/bin/sleep","120"]); pathlib.Path('+repr(str(child_pid))+').write_text(str(p.pid)); time.sleep(120)'
            owned=subprocess.Popen([sys.executable,'-c',code]);unrelated=subprocess.Popen(['/bin/sleep','120'])
            try:
                for _ in range(100):
                    if child_pid.exists():break
                    time.sleep(.02)
                grand=int(child_pid.read_text());grand_birth=birth(grand)
                (root/'runtime/server.json').write_text(json.dumps({'guard_pid':owned.pid,'guard_birth':birth(owned.pid),'gateway_pid':unrelated.pid,'gateway_birth':birth(unrelated.pid)+1}))
                queued=root/'control/commands/queued.json';queued.write_text('{"action":"start"}')
                harness=Path(__file__).resolve().parents[1]/'build/emergency-stop-test'
                result=subprocess.run([str(harness),str(root)],capture_output=True,text=True,timeout=5,check=True)
                self.assertIn('2 managed AI processes',result.stdout)
                self.assertEqual(owned.wait(timeout=3),-9)
                for _ in range(100):
                    if birth(grand)!=grand_birth:break
                    time.sleep(.02)
                self.assertNotEqual(birth(grand),grand_birth,'Descendant still present after emergency stop')
                self.assertIsNone(unrelated.poll(),'Unrelated PID with mismatching birth must survive')
                self.assertTrue((root/'hermes/ESTOP').exists());self.assertTrue((root/'control/emergency-stop.json').exists())
                self.assertFalse(queued.exists())
            finally:
                for process in (owned,unrelated):
                    if process.poll() is None:process.kill()
                    process.wait(timeout=3)
                if child_pid.exists():
                    try:os.kill(int(child_pid.read_text()),9)
                    except ProcessLookupError:pass
if __name__=='__main__':unittest.main()
