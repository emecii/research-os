"""One stdio capability. No arbitrary path, host shell or test set operations."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mcp.server.fastmcp import FastMCP

from bench.lab import evaluate

server = FastMCP("bench")


@server.tool()
def experiment(source: str) -> str:
    """Submit a complete Python forecast(y,h,season) definition and get two development scores. Up to 3 calls."""
    root = Path(sys.argv[2])
    for n in range(1, 4):
        d = root / str(n)
        if d.exists():
            continue
        try:
            _, feedback = evaluate(Path(sys.argv[1]), d, source, float(sys.argv[3]))
        except FileExistsError:
            continue
        return feedback
    return "Limit reached. Stop. The lowest development score is locked."


if __name__ == "__main__":
    server.run()
