"""
FibezX Shared Configuration & Environment Loader
Loads local settings from .env (if present) and environment variables.
"""

import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_FILE = os.path.join(BASE_DIR, ".env")


def load_dotenv(path=ENV_FILE):
    """Populate os.environ with keys from a local .env file without overwriting existing env vars."""
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v


load_dotenv()

ADB_PATH = os.environ.get("ADB_PATH", "adb").strip() or "adb"
SCRCPY_PATH = os.environ.get("SCRCPY_PATH", "scrcpy").strip() or "scrcpy"
DEVICE_SERIAL = os.environ.get("DEVICE_SERIAL", "").strip()

FIBEX_PANEL_BASE = os.environ.get("FIBEX_PANEL_BASE", "http://127.0.0.1:8765").rstrip("/")
FIBEX_API_URL = f"{FIBEX_PANEL_BASE}/api/controls/action"
FIBEX_NOTIFY_URL = f"{FIBEX_PANEL_BASE}/api/notify"
FIBEX_WORK_URL = f"{FIBEX_PANEL_BASE}/api/work"
FIBEX_GOTO_WORK_URL = f"{FIBEX_PANEL_BASE}/api/goto/work"

FIBEX_VISION_PORT = int(os.environ.get("FIBEX_VISION_PORT", "8780"))
FIBEX_BRAIN_DIR = os.environ.get("FIBEX_BRAIN_DIR", "").strip() or BASE_DIR
DESK_JPG = os.path.join(FIBEX_BRAIN_DIR, "desk_snapshot_latest.jpg")


def adb_cmd(*args):
    """Build an adb command list, inserting -s DEVICE_SERIAL when configured."""
    cmd = [ADB_PATH]
    if DEVICE_SERIAL:
        cmd.extend(["-s", DEVICE_SERIAL])
    cmd.extend(args)
    return cmd


def scrcpy_base_cmd():
    """Build the base scrcpy command list, inserting -s DEVICE_SERIAL when configured."""
    cmd = [SCRCPY_PATH]
    if DEVICE_SERIAL:
        cmd.extend(["-s", DEVICE_SERIAL])
    return cmd


def get_gemini_key(explicit_key=None):
    """Return Gemini API key from explicit argument, environment, .env, or ~/.gemini_key."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    load_dotenv()
    val = os.environ.get("GEMINI_API_KEY", "").strip()
    if val:
        return val
    key_file = os.path.expanduser(r"~\.gemini_key")
    if os.path.exists(key_file):
        with open(key_file, "r", encoding="utf-8") as f:
            return f.read().strip()
    return None


def save_env_var(key, value, path=ENV_FILE):
    """Update or append a single key=value entry in .env without clobbering existing keys."""
    lines = []
    found = False
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip().startswith(f"{key}="):
                    lines.append(f"{key}={value}\n")
                    found = True
                else:
                    lines.append(line if line.endswith("\n") else line + "\n")
    if not found:
        lines.append(f"{key}={value}\n")
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)
    os.environ[key] = value
