"""
Launch script for ACM. Kills any existing process on port 8000 first.
Usage: python run.py
"""
import subprocess
import sys
import time
import signal

PORT = 8000

def kill_port(port: int) -> None:
    """Kill any process on the given port (Windows)."""
    try:
        result = subprocess.run(
            ["netstat", "-ano"],
            capture_output=True, text=True, timeout=5
        )
        killed = set()
        for line in result.stdout.splitlines():
            if f":{port}" in line and "LISTENING" in line:
                pid = line.split()[-1]
                if pid.isdigit() and pid not in killed:
                    subprocess.run(["taskkill", "/PID", pid, "/F"],
                                   capture_output=True, timeout=5)
                    killed.add(pid)
                    print(f"[ACM] Killed PID {pid} on port {port}")
        if killed:
            time.sleep(2)  # wait for port release
    except Exception as e:
        print(f"[ACM] Port cleanup: {e}")

if __name__ == "__main__":
    kill_port(PORT)
    print(f"[ACM] Starting on http://localhost:{PORT}")
    print(f"[ACM] Press Ctrl+C to stop\n")
    try:
        proc = subprocess.Popen([
            sys.executable, "-m", "uvicorn",
            "backend.main:app",
            "--host", "0.0.0.0",
            "--port", str(PORT),
        ])
        proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        proc.wait()
        print("\n[ACM] Server stopped.")
