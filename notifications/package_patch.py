"""Patch only the GUI executable/metadata; never restart or rewrite the controller."""
from pathlib import Path
import hashlib,json,os,plistlib,shutil,subprocess
root=Path(__file__).resolve().parents[2];work=root/'work/hermes-notifications';outputs=root/'outputs'
targets=[outputs/'Hermes Control.app',outputs/'Hermes Control 2.app']
def hashes(folder):
 return {str(p.relative_to(folder)):hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob('*') if p.is_file()}
staged=[]
for index,target in enumerate(targets):
 before=hashes(target/'Contents');temp=Path('/private/tmp/hermes-notifications-release')/str(index)/target.name
 temp.parent.mkdir(parents=True,exist_ok=True)
 if temp.exists():shutil.rmtree(temp)
 shutil.copytree(target,temp,copy_function=shutil.copyfile)
 exe=temp/'Contents/MacOS/HermesControl'
 subprocess.run(['xcrun','lipo','-create',str(work/'HermesControl-arm64'),str(work/'HermesControl-x86_64'),'-output',str(exe)],check=True);exe.chmod(0o755)
 info=temp/'Contents/Info.plist';data=plistlib.loads(info.read_bytes());data['CFBundleVersion']='5.1';info.write_bytes(plistlib.dumps(data))
 subprocess.run(['/usr/bin/xattr','-cr',str(temp)],check=True)
 subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(temp)],check=True)
 subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(temp)],check=True)
 assert hashes(temp/'Contents/Resources')==hashes(target/'Contents/Resources'),'Controller/resources changed during staging'
 staged.append((target,temp,before))
(work/'staged.json').write_text(json.dumps([{'target':str(t),'temp':str(s),'before':h} for t,s,h in staged],indent=2))
print('Staged GUI-only patches; controller resources unchanged. No running app or controller was stopped.')
