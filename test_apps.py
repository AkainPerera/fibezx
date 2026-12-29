import subprocess

cmd = """
Get-StartApps | Where-Object { $_.Name -like '*Claude*' -or $_.Name -like '*Antigravity*' } | Format-Table -AutoSize
"""

res = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True)
print(res.stdout)
