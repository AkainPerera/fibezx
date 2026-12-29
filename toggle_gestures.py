"""
Toggle FibezX Air Gestures Daemon
Starts the daemon if not running, or stops it if already running.
"""

import os
import sys
import subprocess
import psutil
import requests
from fibezx_config import FIBEX_NOTIFY_URL

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gesture_daemon.log")
CREATE_NO_WINDOW = 0x08000000

def get_running_daemons():
    pids = []
    my_pid = os.getpid()
    for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
        try:
            if proc.info['pid'] == my_pid:
                continue
            cmd = proc.info.get('cmdline') or []
            cmd_str = " ".join(cmd).lower()
            if "gesture_daemon.py" in cmd_str:
                pids.append(proc.info['pid'])
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return pids

def notify(text, level="ok"):
    try:
        requests.post(FIBEX_NOTIFY_URL, json={
            "title": "Air Gestures",
            "text": text,
            "level": level,
            "wake": True
        }, timeout=2)
    except Exception:
        pass

def main():
    running_pids = get_running_daemons()
    if running_pids:
        print(f"[*] Air Gestures is running (PIDs: {running_pids}). Stopping...")
        for pid in running_pids:
            try:
                p = psutil.Process(pid)
                p.terminate()
            except Exception:
                pass
        
        # Clean up any leftover scrcpy
        for proc in psutil.process_iter(['name']):
            try:
                if proc.info['name'] and 'scrcpy' in proc.info['name'].lower():
                    proc.kill()
            except Exception:
                pass

        notify("Air Gestures Disabled ⏹️", "warn")
        print("[+] Air Gestures daemon stopped.")
    else:
        print("[*] Starting Air Gestures Daemon in background...")
        script = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gesture_daemon.py")
        py = sys.executable
        
        subprocess.Popen(
            [py, script, "--log"],
            creationflags=CREATE_NO_WINDOW
        )
        notify("Air Gestures Active! 👋 Wave left/right to flip pages", "ok")
        print(f"[+] Air Gestures started in background. Logging to: {LOG_FILE}")

if __name__ == "__main__":
    main()
