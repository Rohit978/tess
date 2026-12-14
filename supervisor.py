import subprocess
import sys
import os

# TESS CLI Supervisor
# Runs TESS directly in this console window (no background server, no web popups).

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

def main():
    env = os.environ.copy()
    env["PYTHONPATH"] = SCRIPT_DIR + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONUTF8"] = "1"     # Force UTF-8 I/O — avoids emoji UnicodeEncodeError

    cmd = [sys.executable, "-m", "tess_cli"] + sys.argv[1:]

    try:
        subprocess.run(
            cmd,
            cwd=SCRIPT_DIR,
            env=env,
            check=False,
        )
    except KeyboardInterrupt:
        print("\n[TESS] Stopped by user.")

if __name__ == "__main__":
    main()
