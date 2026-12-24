"""Replay one frozen development failure with a single untrusted candidate.

Only the pinned, networkless Docker container executes cells. Host-side
references are independent of all worker output. Worker diagnostics (including
reported reads) are corroborating evidence, never a security boundary.
"""
import csv
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import json
import math
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import tempfile
import time
import uuid

IMAGE = "sha256:12b6ee73eecff585118856336a8bb7c953b7011d7301096f24c2f8c0048671fe"
CASES = {
    6: ("2021_03_06", "metric_container.csv", (2, 3),
        "6f6165bf173730a770c9519bc698ea5101975389d542599919067228139f49b7"),
    101: ("2021_03_24", "metric_app.csv", (1, 2, 3),
          "524271f354eb8c99d0258da6786460843192da26082d0dc1f74e5ba68cf65dbd"),
}

# This program runs only as the entry point of the isolated worker. Mirror the
# frozen IPython kernel, including mutations made before a failed statement.
_WORKER = r"""
import contextlib, io, json, os, sys
import pandas as pd
from IPython.core.interactiveshell import InteractiveShell

args = json.load(sys.stdin)
protocol = sys.stdout
shell = InteractiveShell()
shell.user_ns['pd'] = pd
pd.set_option('display.width',427)
pd.set_option('display.max_columns',10)
pd.set_option('display.max_rows',10)
class Limited(io.StringIO):
    def write(self,value):
        if self.tell()+len(value)>65536:
            raise RuntimeError('Output limit exceeded')
        return super().write(value)
def cell(src):
    stream=Limited()
    with contextlib.redirect_stdout(stream), contextlib.redirect_stderr(stream):
        execution=shell.run_cell(src,store_history=False)
        exc=execution.error_before_exec or execution.error_in_exec
        value=str(execution.result) if execution.result is not None else stream.getvalue()
        return ('' if exc is None else type(exc).__name__,
                '' if exc is None else type(exc).__name__ + ': ' + str(exc)[:2000],
                value[:65536] if exc is None else '')
prefix=[]
for src,expected in args['prefix']:
    kind,message,_=cell(src)
    prefix.append(dict(success=not kind,error_type=kind,error=message))
    if message!=expected:
        break
ok=len(prefix)==len(args['prefix']) and all(p['error']==e for p,(_,e) in zip(prefix,args['prefix']))
reads=set()
def audit(event,values):
    if event=='open' and isinstance(values[0],(str,bytes)):
        path=os.path.abspath(os.fsdecode(values[0]))
        if path in args['files']:
            reads.add(path.removeprefix('/workspace/'))
if ok:
    sys.addaudithook(audit)
    kind,error,output=cell(args['code'])
else:
    kind,error,output='Mismatch','Prefix did not reproduce archived execution',''
protocol.write(json.dumps(dict(prefix=prefix,prefix_ok=ok,success=ok and not kind,
                               output=output,error=error,reads=sorted(reads)))+'\n')
protocol.flush()
"""


@lru_cache(maxsize=4)
def _reference(row, path, size, mtime):
    with path.open(newline="") as stream:
        rows = csv.reader(stream)
        columns = next(rows)
        if row == 101:
            tc = columns.index("tc")
            return dict(columns=columns, tc_values=sorted({r[tc] for r in rows}))
        if columns != ["timestamp", "cmdb_id", "kpi_name", "value"]:
            raise ValueError("Unexpected metric schema")
        values = [(int(t), float(v)) for t, target, kpi, v in rows
                  if target == "Tomcat04" and kpi == "OSLinux-CPU_CPU_CPUCpuUtil" and v]
    ordered = sorted(v for _, v in values if math.isfinite(v))
    if not ordered:
        raise ValueError("Missing target series")
    # Linear interpolation, matching pandas.Series.quantile(0.95).
    pos = .95 * (len(ordered)-1)
    lo = math.floor(pos)
    p95 = ordered[lo] + (pos-lo)*(ordered[math.ceil(pos)]-ordered[lo])
    start = int(datetime(2021, 3, 6, 18, 30, tzinfo=timezone(timedelta(hours=8))).timestamp())
    hits = sorted((t,v) for t,v in values if start <= t <= start+1800 and v > p95)
    return dict(p95=p95, count=len(hits), target_count=len(ordered),
                anomaly_timestamps=[t for t,_ in hits], anomaly_values=[v for _,v in hits])


def _exchange(docker, command, name, packet, deadline):
    # Bound both time and stdout even if a cell writes directly to the protocol.
    with tempfile.TemporaryFile() as data:
        data.write(json.dumps(packet).encode())
        data.seek(0)
        proc = subprocess.Popen(command, stdin=data, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, start_new_session=True)
        try:
            buf = bytearray()
            with selectors.DefaultSelector() as sel:
                sel.register(proc.stdout,selectors.EVENT_READ)
                while True:
                    left = deadline-time.monotonic()
                    if left <= 0 or not sel.select(left):
                        raise TimeoutError("Bank worker deadline exceeded")
                    chunk = os.read(proc.stdout.fileno(),65536)
                    if not chunk:
                        break
                    buf.extend(chunk)
                    if len(buf)>1024*1024:
                        raise ValueError("Bank worker output exceeded limit")
            if proc.wait(timeout=max(.01,deadline-time.monotonic())) != 0:
                raise RuntimeError("Bank sandbox failed to start or terminated")
            return json.loads(buf)
        finally:
            proc.stdout.close()
            forced = proc.poll() is None
            if forced:
                proc.kill()
                proc.wait(timeout=1)
            # Also remove detached descendants after timeouts or invalid output.
            if forced or proc.returncode:
                subprocess.run([docker,"rm","-f",name],stdout=subprocess.DEVNULL,
                               stderr=subprocess.DEVNULL,timeout=5,check=False)


def execute(root: Path, row: int, step: int, code: str) -> dict:
    start = time.monotonic()
    if row not in CASES or step not in CASES[row][2]:
        raise ValueError("Only the five frozen K development failures are permitted")
    if not isinstance(code,str) or not code.strip() or len(code.encode())>65536:
        raise ValueError("Invalid candidate")
    root = Path(root).resolve(strict=True)
    date, filename, _, pin = CASES[row]
    result = dict(prefix_ok=False, success=False, output="", error="", reads=[], prefix=[],
                  image=IMAGE, date=date, reference={})
    try:
        raw = (root/f"build/bank-repair/K-{row}.json").read_bytes()
        if hashlib.sha256(raw).hexdigest()!=pin:
            raise ValueError("Frozen K trace digest mismatch")
        cells = json.loads(raw)["cell_events"][:step]
        prefix = [(c["code"], "" if c["success"] else c["error"].strip().splitlines()[-1]) for c in cells]
        if len(prefix)!=step or not prefix[-1][1]:
            raise ValueError("Invalid recorded failure")
        docker = shutil.which("docker")
        if not docker:
            raise RuntimeError("Docker unavailable")
        name = "research-bank-"+uuid.uuid4().hex
        cmd = [docker,"run","--name",name,"--rm","-i","--pull=never","--network=none",
               "--read-only","--user=65534:65534","--cap-drop=ALL","--security-opt=no-new-privileges",
               "--pids-limit=64","--cpus=1","--memory=1g","--memory-swap=1g","--ulimit=nofile=256:256",
               "--shm-size=16m","--log-driver=none","--no-healthcheck","--init",
               "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=64m,mode=1777","--workdir=/workspace",
               "-e","HOME=/tmp","-e","IPYTHONDIR=/tmp/ipython","-e","MPLCONFIGDIR=/tmp/matplotlib",
               "-e","OPENBLAS_NUM_THREADS=1","-e","OMP_NUM_THREADS=1","--entrypoint=python"]
        files = []
        for day in ("2021_03_05",date):
            relative = f"dataset/Bank/telemetry/{day}/metric/{filename}"
            source = root/"source/OpenRCA"/relative
            if (source.resolve(strict=True)!=source or not source.is_file()
                    or any(c in str(source) for c in ",\n\r")):
                raise ValueError("Invalid metric mount")
            target = "/workspace/"+relative
            files.append(target)
            cmd.extend(["--mount",f"type=bind,source={source},target={target},readonly"])
        stat = source.stat()
        result["reference"] = _reference(row,source,stat.st_size,stat.st_mtime_ns)
        cmd.extend([IMAGE,"-I","-u","-c",_WORKER])
        reply = _exchange(docker,cmd,name,dict(code=code,prefix=prefix,files=files),start+15)
        if (not isinstance(reply,dict) or set(reply)!={"prefix_ok","success","output","error","reads","prefix"}
                or not isinstance(reply["prefix"],list) or not isinstance(reply["reads"],list)
                or not all(isinstance(s,str) and "/workspace/"+s in files for s in reply["reads"])
                or type(reply["prefix_ok"]) is not bool or type(reply["success"]) is not bool
                or not isinstance(reply["output"],str) or not isinstance(reply["error"],str)):
            raise ValueError("Invalid Bank worker response")
        if reply["prefix_ok"] and [p["error"] for p in reply["prefix"]] != [e for _,e in prefix]:
            raise ValueError("Prefix evidence mismatch")
        result.update(reply)
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        result["error"] = str(exc)[:300]
    result["seconds"] = round(time.monotonic()-start,3)
    return result
