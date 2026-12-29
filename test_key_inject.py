import ctypes
from ctypes import wintypes

class KEY_EVENT_RECORD(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("UnicodeChar", wintypes.WCHAR), ("AsciiChar", wintypes.CHAR)]
    _anonymous_ = ("uChar",)
    _fields_ = [
        ("bKeyDown", wintypes.BOOL),
        ("wRepeatCount", wintypes.WORD),
        ("wVirtualKeyCode", wintypes.WORD),
        ("wVirtualScanCode", wintypes.WORD),
        ("uChar", _U),
        ("dwControlKeyState", wintypes.DWORD),
    ]

class INPUT_RECORD(ctypes.Structure):
    class _Event(ctypes.Union):
        _fields_ = [("KeyEvent", KEY_EVENT_RECORD)]
    _anonymous_ = ("Event",)
    _fields_ = [
        ("EventType", wintypes.WORD),
        ("Event", _Event),
    ]

KEY_EVENT = 0x0001
VK_RETURN = 0x0D

def make_key_event(char, vk, down=True):
    rec = INPUT_RECORD()
    rec.EventType = KEY_EVENT
    rec.KeyEvent.bKeyDown = down
    rec.KeyEvent.wRepeatCount = 1
    rec.KeyEvent.wVirtualKeyCode = vk
    rec.KeyEvent.wVirtualScanCode = 0
    rec.KeyEvent.UnicodeChar = char
    rec.KeyEvent.dwControlKeyState = 0
    return rec

def send_key_to_pid(pid, char='y', vk=ord('Y')):
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.FreeConsole()
    if not kernel32.AttachConsole(pid):
        print(f"Failed to attach to {pid}: error {ctypes.get_last_error()}")
        return False
    
    try:
        STD_INPUT_HANDLE = -10
        h_in = kernel32.GetStdHandle(STD_INPUT_HANDLE)
        
        # Press key, release key, press enter, release enter
        records = (INPUT_RECORD * 4)(
            make_key_event(char, vk, True),
            make_key_event(char, vk, False),
            make_key_event('\r', VK_RETURN, True),
            make_key_event('\r', VK_RETURN, False)
        )
        written = wintypes.DWORD()
        res = kernel32.WriteConsoleInputW(h_in, records, 4, ctypes.byref(written))
        print(f"WriteConsoleInputW result: {res}, written: {written.value}")
        return bool(res)
    finally:
        kernel32.FreeConsole()

print("Helper defined and loaded cleanly!")
