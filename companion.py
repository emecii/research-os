"""A per-session macOS login agent. Only an explicitly installed session can run."""

import ctypes
import hashlib
import json
import os
import plistlib
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import zipfile
from http.client import HTTPException
from pathlib import Path

import node
import session_runner
from worker import BoardError


def _keychain(label, operation, token=None):
    """Use the native login Keychain API. No secret in argv, plist or a child env."""
    lib = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
    service = label.encode("ascii")
    identity = (None, len(service), service, 7, b"session")
    size = ctypes.c_uint32()
    data, item = ctypes.c_void_p(), ctypes.c_void_p()
    result = lib.SecKeychainFindGenericPassword(
        *identity,
        ctypes.byref(size) if operation == "get" else None,
        ctypes.byref(data) if operation == "get" else None,
        ctypes.byref(item),
    )
    try:
        if operation == "put":
            value = token.encode("ascii")
            if result == -25300:  # errSecItemNotFound
                result = lib.SecKeychainAddGenericPassword(
                    *identity, len(value), value, None
                )
            elif result == 0:
                result = lib.SecKeychainItemModifyAttributesAndData(
                    item, None, len(value), value
                )
        elif operation == "delete":
            if result == -25300:
                return
            if result == 0:
                result = lib.SecKeychainItemDelete(item)
        elif operation == "get" and result == 0:
            return ctypes.string_at(data, size.value).decode("ascii")
        if result:
            raise node.NodeError(
                f"Login Keychain unavailable ({result}). Unlock it and reinstall."
            )
    finally:
        if data.value:
            lib.SecKeychainItemFreeContent(None, data)
        if item.value:
            lib.CFRelease(item)


def _write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def _launch(*arguments):
    return (
        subprocess.run(
            ["/bin/launchctl", *arguments],
            timeout=30,
            check=False,
            env={"HOME": str(Path.home())},
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def _label(args):
    origin = hashlib.sha256(args.url.encode()).hexdigest()[:24]
    return f"org.research-os.session.{origin}.{args.session}"


def _plist(args, label, runner):
    # Never persist the whole terminal environment (tokens, shell hooks, etc.).
    paths = [str(Path(shutil.which(args.harness)).absolute().parent)]
    if args.allow_experiments and (docker := shutil.which("docker")):
        paths.append(str(Path(docker).absolute().parent))
    paths.extend(
        [
            "/opt/homebrew/bin",
            "/usr/local/bin",
            "/usr/bin",
            "/bin",
            "/usr/sbin",
            "/sbin",
        ]
    )
    cmd = [
        str(Path(sys.executable).resolve()),
        "-I",
        str(runner),
        "--companion",
        "run",
        "--url",
        args.url,
        "--session",
        str(args.session),
        "--harness",
        args.harness,
        "--model",
        args.model,
        "--allow-external",
        "--timeout",
        str(args.timeout),
        "--poll-interval",
        str(args.poll_interval),
        "--watch-seconds",
        "3600",
    ]
    if args.allow_experiments:
        cmd.append("--allow-experiments")
    if args.allow_autonomy:
        cmd.append("--allow-autonomy")
    return plistlib.dumps(
        {
            "Label": label,
            "ProgramArguments": cmd,
            "EnvironmentVariables": {"PATH": os.pathsep.join(dict.fromkeys(paths))},
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "ThrottleInterval": 20,
            "ProcessType": "Background",
        }
    )


def _monitor(args, report):
    """Reconnect to the board. Never replay a previously claimed turn locally."""
    failures = 0
    last_update = None

    def request(url, path, data=None):
        nonlocal failures, last_update
        response = node._request(url, path, data)
        if path.endswith(("/poll", "/pulse")) or (
            path.endswith("/experiment-poll") and response.get("job")
        ):
            now = time.monotonic()
            if failures or last_update is None or now - last_update >= 30:
                report("connected")
                last_update = now
            failures = 0
        return response

    while True:
        try:
            session_runner.serve(args, request, None)
            continue
        except BoardError as exc:
            if exc.status in (401, 403, 404):
                report("key expired or revoked")
                return
        except (
            OSError,
            HTTPException,
            RuntimeError,
            ValueError,
            KeyError,
            TypeError,
            subprocess.SubprocessError,
        ):
            pass
        failures = min(failures + 1, 7)
        report("reconnecting")
        time.sleep(random.uniform(0.8, 1) * min(2**failures, 120))


def _terminate(*_):
    # Let the existing harness cleanup and lease release run on launchctl bootout.
    raise KeyboardInterrupt


def main(args, token):
    if sys.platform != "darwin":
        raise node.NodeError("The login companion requires macOS")
    if not args.session or args.session < 1:
        raise node.NodeError("Specify a positive --session ID")
    label = _label(args)
    domain = f"gui/{os.getuid()}"
    service = domain + "/" + label
    home = Path.home() / "Library"
    root = home / "Application Support" / "Research OS" / label
    runner = root / "agent.pyz"
    state = root / "status.json"
    plist = home / "LaunchAgents" / (label + ".plist")

    def report(value):
        _write(
            state, json.dumps({"state": value, "updated": int(time.time())}).encode()
        )

    def remove():
        if _launch("print", service) and not _launch("bootout", service):
            raise node.NodeError(
                "Could not stop this login agent. Try again after login."
            )
        plist.unlink(missing_ok=True)
        _keychain(label, "delete")
        if root.exists():
            shutil.rmtree(root)

    if args.companion == "status":
        installed = plist.is_file()
        loaded = _launch("print", service)
        status = {"state": "starting", "updated": 0}
        if state.exists():
            status = json.loads(state.read_bytes())
        if not installed:
            status["state"] = "absent"
        elif not loaded or (
            status["state"] in ("starting", "connected", "reconnecting")
            and time.time() - status["updated"] > 150
        ):
            status["state"] = "stopped"
        print(
            json.dumps(
                dict(installed=installed, loaded=loaded, session=args.session, **status)
            )
        )
        return
    if args.companion == "uninstall":
        remove()
        print("Companion removed. Use Disconnect on the board to revoke the key.")
        return
    if (
        args.harness not in ("codex", "claude")
        or not args.allow_external
        or args.doctor
    ):
        raise node.NodeError(
            "Use Codex or Claude with --allow-external for this companion"
        )
    if args.companion == "run":
        if Path(sys.argv[0]).resolve() != runner.resolve() or not plist.is_file():
            raise node.NodeError("Use --companion install to start the login agent")
        if plistlib.loads(plist.read_bytes())["ProgramArguments"][2:] != sys.argv:
            raise node.NodeError("Reinstall to change companion permissions")
        signal.signal(signal.SIGTERM, _terminate)
        marker = node._prompted_token.set(_keychain(label, "get"))
        try:
            _monitor(args, report)
        except KeyboardInterrupt:
            report("stopped")
        finally:
            node._prompted_token.reset(marker)
        return

    if args.companion != "install" or not token:
        raise node.NodeError("Install with --prompt-token and a dedicated session key")
    source = Path(sys.argv[0])
    if not zipfile.is_zipfile(source):
        raise node.NodeError("Install from the board's downloaded agent.pyz")
    node.local_check(args, False)
    marker = node._prompted_token.set(token)
    try:
        scope = node._request(args.url, "session").get("scope", {})
    finally:
        node._prompted_token.reset(marker)
    if (scope.get("session_id"), scope.get("harness"), scope.get("model")) != (
        args.session,
        args.harness,
        args.model,
    ):
        raise node.NodeError("Use a dedicated key for this session, harness and model")
    content = source.read_bytes()
    definition = _plist(args, label, runner)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    plist.parent.mkdir(parents=True, exist_ok=True)
    if _launch("print", service) and not _launch("bootout", service):
        raise node.NodeError("Could not stop the existing login agent")
    _keychain(label, "put", token)
    try:
        _write(runner, content)
        _write(plist, definition)
        report("starting")
        if not _launch("bootstrap", domain, str(plist)):
            raise node.NodeError("Login agent failed to load. Check macOS Login Items.")
    except BaseException:
        remove()
        raise
    print(
        f"Installed login companion for session {args.session}. Use --companion status to check it."
    )
