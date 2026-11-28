from pathlib import Path
import hashlib,json,os,shutil,subprocess
root=Path(__file__).resolve().parents[2];work=root/'work/hermes-notifications'
def hashes(folder):return {str(p.relative_to(folder)):hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.rglob('*') if p.is_file()}
stages=json.loads((work/'staged.json').read_text())
for row in stages:
 target=Path(row['target']);assert hashes(target/'Contents')==row['before'],'App changed since staging; refusing to overwrite another update'
for index,row in enumerate(stages):
 target=Path(row['target']);temp=Path(row['temp']);backup=work/'backups'/str(index);backup.mkdir(parents=True,exist_ok=True)
 for relative in ('Contents/MacOS/HermesControl','Contents/Info.plist','Contents/_CodeSignature/CodeResources'):
  dst=target/relative;src=temp/relative;old=backup/Path(relative).name
  if not old.exists():shutil.copyfile(dst,old)
  replacement=dst.with_name(dst.name+'.notification-update');shutil.copyfile(src,replacement)
  if relative.endswith('/HermesControl'):replacement.chmod(0o755)
  os.replace(replacement,dst)
 assert hashes(target/'Contents/Resources')==hashes(temp/'Contents/Resources')
subprocess.run(['/usr/bin/ditto','-c','-k','--norsrc','--noextattr','--keepParent',stages[0]['temp'],str(root/'outputs/Hermes Control.zip')],check=True)
verify=Path('/private/tmp/hermes-notifications-zip-verify');verify.mkdir(exist_ok=True)
subprocess.run(['/usr/bin/ditto','-x','-k',str(root/'outputs/Hermes Control.zip'),str(verify)],check=True)
subprocess.run(['/usr/bin/codesign','--verify','--deep','--strict',str(verify/'Hermes Control.app')],check=True)
print('Patched existing GUI files and verified extracted ZIP. Controller/resources remained byte-for-byte unchanged; no processes were stopped.')
