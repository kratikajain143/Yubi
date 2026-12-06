"""Cross-platform one-command runner (equivalent to `make run`)."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def run_step(cmd: list[str], cwd: Path = ROOT) -> None:
    print(f"[run_all] Executing: {' '.join(cmd)}", flush=True)
    subprocess.run(cmd, cwd=str(cwd), check=True)


def main() -> None:
    npm_cmd = "npm.cmd" if sys.platform == "win32" else "npm"
    run_step([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"])
    run_step([npm_cmd, "ci", "--no-audit", "--no-fund"], cwd=ROOT / "frontend")
    run_step([npm_cmd, "run", "build"], cwd=ROOT / "frontend")
    run_step([sys.executable, "scripts/generate_sample_data.py"])
    print("[run_all] Starting API + Dashboard at http://localhost:8000", flush=True)
    run_step([sys.executable, "-m", "uvicorn", "src.api.app:app", "--host", "0.0.0.0", "--port", "8000"])


if __name__ == "__main__":
    main()
