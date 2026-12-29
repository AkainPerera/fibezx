import subprocess
from fibezx_config import adb_cmd

# Test wake
res = subprocess.run(adb_cmd("shell", "input", "keyevent", "KEYCODE_WAKEUP"), capture_output=True, text=True)
print("Wakeup returncode:", res.returncode)
