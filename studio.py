"""Start the local board with separate offline analyst and verifier processes."""

import argparse
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading

from server import make_server


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="research.db")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument(
        "--allow-literature",
        action="store_true",
        help="Allow explicitly supplied bibliography queries to reach Crossref",
    )
    args = p.parse_args()
    os.umask(0o077)
    done = threading.Event()

    def stop(*_):
        done.set()

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    with make_server(args.port, args.db) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        children = []
        try:
            print(f"Local Research OS at {url}/?view=objectives", flush=True)
            for name, stages in [
                ("CPU analyst", "plan,execute"),
                ("Independent audit", "verify"),
            ]:
                cmd = [
                    sys.executable,
                    str(Path(__file__).with_name("node.py")),
                    "--url",
                    url,
                    "--name",
                    name,
                    "--stages",
                    stages,
                    "--watch-seconds",
                    "3600",
                    "--limit",
                    "100",
                    "--poll-interval",
                    "2",
                ]
                if args.allow_literature:
                    cmd.append("--allow-literature")
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if not k.startswith("RESEARCH_OS_")
                }
                children.append(subprocess.Popen(cmd, env=env, start_new_session=True))
            while not done.wait(1):
                for child in children[:]:
                    if child.poll() is not None:
                        children.remove(child)
                        print(
                            f"Worker exited ({child.returncode}). Board stays available. Restart studio to reconnect.",
                            flush=True,
                        )
        finally:
            for child in children:
                if child.poll() is None:
                    child.terminate()
                try:
                    child.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait()
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
