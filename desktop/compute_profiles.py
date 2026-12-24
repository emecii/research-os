"""Trusted capability discovery and declarative Apple GPU jobs for Studio."""
import hashlib
import json
import math
from pathlib import Path
import platform
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
if (HERE / "build.sh").is_file():
    sys.path.insert(0, str(HERE.parent))
import sandbox_run
import metal_run


def discover():
    result = {"science": None, "metal": None}
    try:
        cfg = sandbox_run.science_profile()
        result["science"] = {k: cfg[k] for k in ("image_id","packages")}
    except (RuntimeError, ValueError, KeyError, OSError):
        pass
    try:
        test = metal_run.compute({"operation":"add","a":[1],"b":[2]},5)
        if test["output"] == [3]:
            result["metal"] = {"device":test["device"]}
    except (RuntimeError, ValueError, OSError):
        pass
    return result


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate key in GPU input.")
    return obj


def resolve(files):
    """Resolve inert file references against explicit input bytes only."""
    sources = {f["name"]:f["content"] for f in files}
    parsed = {}
    spec = json.loads(sources.pop("operation.json"), object_pairs_hook=unique)
    if not isinstance(spec,dict) or set(spec) != ({"operation","a","b","shape"} if spec.get("operation")=="matmul" else {"operation","a","b"}):
        raise ValueError("Use only operation, a, b, and shape for matrix multiplication.")

    def number(v):
        if isinstance(v,dict):
            if set(v)!={"file","path"} or not isinstance(v["file"],str) or v["file"] not in sources:
                raise ValueError("A GPU operand must reference an attached JSON file.")
            name,path=v["file"],v["path"]
            if not isinstance(path,list) or len(path)>32:
                raise ValueError("Expected a list of at most 32 JSON keys or indices.")
            if name not in parsed:
                parsed[name]=json.loads(sources[name],object_pairs_hook=unique)
            v=parsed[name]
            for key in path:
                if isinstance(v,dict) and isinstance(key,str) and key in v:
                    v=v[key]
                elif isinstance(v,list) and type(key) is int and 0<=key<len(v):
                    v=v[key]
                else:
                    raise ValueError("Missing numeric value at the selected JSON path.")
        if type(v) not in (int,float) or abs(v)>3.4028234e38 or not math.isfinite(v):
            raise ValueError("Metal requires finite Float32 operands.")
        return v

    for name in ("a","b"):
        if not isinstance(spec[name],list) or not spec[name]:
            raise ValueError("Supply two nonempty numeric arrays.")
        spec[name] = [number(v) for v in spec[name]]
    if spec["operation"]=="matmul":
        dims=spec["shape"]
        if not isinstance(dims,list) or len(dims)!=3 or not all(type(n) is int and 1<=n<=512 for n in dims):
            raise ValueError("Expected matrix dimensions [m,k,n] in 1–512.")
        size=dims[0]*dims[2]
    else:
        size=len(spec["a"])
    if size>1500:
        raise ValueError("Keep the GPU output within 1,500 numbers and 32,000 bytes.")
    return spec


def metal_experiment(files,entrypoint,timeout,image_id):
    sandbox_run._validate(files)
    if entrypoint!="operation.json" or not any(f["name"]==entrypoint for f in files):
        raise ValueError("Metal expects operation.json.")
    if type(timeout) is not int or not 1<=timeout<=60:
        raise ValueError("Invalid GPU time limit.")
    start=time.monotonic()
    if not metal_run.BINARY.is_file():
        raise RuntimeError("Metal helper unavailable. Reinstall the Mac app.")
    digest="sha256:"+hashlib.sha256(metal_run.BINARY.read_bytes()).hexdigest()
    identity="metal:1:"+digest.split(":")[1]
    if image_id is not None and image_id!=identity:
        raise ValueError("The Metal helper has changed. Create a new verification plan.")
    spec=resolve(files)
    r=metal_run.compute(spec,timeout)
    values=r["output"]
    obj=dict(operation=r["operation"],output=values,count=len(values),first=values[0])
    content=json.dumps(obj,allow_nan=False,sort_keys=True,separators=(",",":"))
    receipt=sandbox_run._decode(json.dumps(dict(exit_code=0,stdout="",stderr="",
        files=[dict(name="result.json",content=content)])))
    return dict(receipt, device=r["device"],operation=r["operation"],gpu_ms=r["gpu_ms"],
                precision=r["precision"],image_id=identity,image_digest=digest,
                platform=f"metal/{platform.machine()}/{r['device']}",duration_ms=round(1000*(time.monotonic()-start)))


if __name__=="__main__":
    print(json.dumps(discover()))
