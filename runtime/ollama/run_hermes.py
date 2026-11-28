"""Capture bounded Hermes end-to-end evidence; cancel gateway work on timeout."""
import json
from pathlib import Path
import subprocess
import sys
import time

root=Path(__file__).resolve().parent
name=sys.argv[1]
toolsets=sys.argv[2]
prompt=Path(sys.argv[3]).read_text()
cmd=["/Users/jamesadams/.local/bin/hermes","chat","--ignore-rules","-t",toolsets,
     "--max-turns","15","--format","stream-json","-q",prompt]
if len(sys.argv)>4:
    cmd.remove('--ignore-rules')
    cmd[2:2]=['--in',str(Path(sys.argv[4]).resolve())]
start=time.monotonic()
with (root/(name+".jsonl")).open("w") as out:
    p=subprocess.Popen(cmd,stdout=out,stderr=subprocess.STDOUT)
    try:
        code=p.wait(timeout=660)
    except subprocess.TimeoutExpired:
        subprocess.run(["/Users/jamesadams/.local/bin/hermes","gateway","stop","--yes"],timeout=30,capture_output=True)
        p.terminate()
        try: p.wait(timeout=5)
        except subprocess.TimeoutExpired: p.kill();p.wait()
        code=124
record={"name":name,"exit_code":code,"seconds":round(time.monotonic()-start,2)}
(root/(name+"-status.json")).write_text(json.dumps(record))
print(json.dumps(record))
print((root/(name+".jsonl")).read_text()[-14000:])
