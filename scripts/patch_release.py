from pathlib import Path
import subprocess,shutil,json,plistlib,sys,os,signal,time,zipfile,hashlib
base=Path(__file__).resolve().parent;outputs=base.parents[1]/'outputs'
release_path=base/'release.json';release=json.loads(release_path.read_text())
sources=sorted([*base.glob('Sources/*.swift'),*base.glob('backend/*.py'),base/'runtime_guard.py',base/'config.json',Path(__file__).resolve()])
fingerprint=hashlib.sha256(b''.join(str(p.relative_to(base)).encode()+b'\0'+p.read_bytes() for p in sources)).hexdigest()
if release.get('source_hash') and release['source_hash']!=fingerprint:
    parts=release['version'].split('.');parts[-1]=str(int(parts[-1])+1);release['version']='.'.join(parts)
    release['iteration']+=1;release['build']+=1
release['source_hash']=fingerprint
version=release['version']

# Resolve explicitly: base is workspace/work/hermes-control.
outputs=base.parent.parent/'outputs';temp=Path(f'/private/tmp/hermes-control-{version}/Hermes Control.app');temp.parent.mkdir(exist_ok=True)
shutil.copytree(outputs/'Hermes Control.app',temp,copy_function=shutil.copyfile,dirs_exist_ok=True)
for source in (base/'backend').glob('*.py'):shutil.copyfile(source,temp/'Contents/Resources/backend'/source.name)
shutil.copyfile(base/'config.json',temp/'Contents/Resources/config.json')
shutil.copyfile(base/'build/Hermes.icns',temp/'Contents/Resources/Hermes.icns')
subprocess.run(['xcrun','lipo','-create',str(base/'build/HermesControl-arm64'),str(base/'build/HermesControl-x86_64'),'-output',str(temp/'Contents/MacOS/HermesControl')],check=True)
(temp/'Contents/MacOS/HermesControl').chmod(0o755)
info=temp/'Contents/Info.plist';data=plistlib.loads(info.read_bytes());data['CFBundleShortVersionString']=version;data['CFBundleVersion']=str(release['build']);data['HermesIteration']=release['iteration'];data['CFBundleIconFile']='Hermes.icns';data['CFBundleName']='Hermes Control 3';data['CFBundleDisplayName']='Hermes Control 3';info.write_bytes(plistlib.dumps(data))
subprocess.run(['/usr/bin/xattr','-cr',str(temp)],check=True)
subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(temp)],check=True)
subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(temp)],check=True)
sys.path.insert(0,str(base/'backend'));from services import birth
home=Path.home()/'.hermes/control-center';state=json.loads((home/'state.json').read_text())
if state.get('active') or not state.get('safe_to_close'):raise RuntimeError('Installed controller has active or unverified work; no installed copy was changed')
backup=base/f'backups/before-{version}';backup.mkdir(parents=True,exist_ok=True)
for name in ('state.json','workflow-incubator.json','events.jsonl'):
 if (home/name).exists():shutil.copyfile(home/name,backup/name)
pid=state.get('backend_pid');identity=state.get('backend_birth')
if identity and birth(pid)==identity:
 os.kill(pid,signal.SIGTERM)
 for _ in range(100):
  if birth(pid)!=identity:break
  time.sleep(.05)
 if birth(pid)==identity:raise RuntimeError('Idle old controller did not exit; no installed copy was changed')
for name in ('Hermes Control.app','Hermes Control 3.app'):
 target=outputs/name
 if target.exists() and not (backup/name).exists():shutil.copytree(target,backup/name,copy_function=shutil.copyfile)
 shutil.copytree(temp,target,copy_function=shutil.copyfile,dirs_exist_ok=True,ignore=shutil.ignore_patterns('HermesControl'))
 executable=target/'Contents/MacOS/HermesControl'
 replacement=executable.with_suffix('.new');shutil.copyfile(temp/'Contents/MacOS/HermesControl',replacement);replacement.chmod(0o755);os.replace(replacement,executable)
subprocess.run(['/usr/bin/ditto','-c','-k','--norsrc','--noextattr','--keepParent',str(temp),str(outputs/'Hermes Control.zip')],check=True)
subprocess.run(['/usr/bin/ditto','-x','-k',str(outputs/'Hermes Control.zip'),f'/private/tmp/hermes-control-{version}-verify'],check=True)
subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',f'/private/tmp/hermes-control-{version}-verify/Hermes Control.app'],check=True)
assert (home/'workflow-incubator.json').read_bytes()==(backup/'workflow-incubator.json').read_bytes()
print('Patched both existing app copies; desktop alias target preserved. Saved incubator checkpoint unchanged. ZIP verified.')

release_path.write_text(json.dumps(release,indent=2)+"\n")
print(f"Installed V{version}({release['iteration']})")
