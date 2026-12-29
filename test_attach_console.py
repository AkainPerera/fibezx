import ctypes

kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)

# Free own console first
kernel32.FreeConsole()

# Now attach to target process console
pid = 29176
res = kernel32.AttachConsole(pid)
err = ctypes.get_last_error()
print(f"AttachConsole({pid}) result: {res}, last error: {err}")
if res:
    print("ATTACHED SUCCESSFULLY!")
    # Check GetStdHandle
    STD_INPUT_HANDLE = -10
    h_in = kernel32.GetStdHandle(STD_INPUT_HANDLE)
    print("h_in:", h_in)
    kernel32.FreeConsole()
