import os
import subprocess
from fibezx_config import load_dotenv

load_dotenv()

# Test if shell:AppsFolder\Claude_pzs8sxrjxfjjc!Claude works
cmd1 = 'Start-Process "shell:AppsFolder\\Claude_pzs8sxrjxfjjc!Claude"'
r1 = subprocess.run(["powershell", "-NoProfile", "-Command", cmd1], capture_output=True, text=True)
print("Claude launch exit code:", r1.returncode, r1.stderr)

# Test configurable Antigravity executable path
ag_exe = os.environ.get("ANTIGRAVITY_EXE", r"%LOCALAPPDATA%\Programs\Antigravity\Antigravity.exe")
ag_exe = os.path.expandvars(ag_exe)
cmd2 = f'Start-Process "{ag_exe}"'
r2 = subprocess.run(["powershell", "-NoProfile", "-Command", cmd2], capture_output=True, text=True)
print("Antigravity launch exit code:", r2.returncode, r2.stderr)
