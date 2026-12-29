"""
FibezX High-Accuracy MediaPipe Vision, Air Gesture, Presence & 1-Tap Approval Server
Port: 8780 (Reversed over ADB to Android Phone)

Features:
1. Accurate Intentional Swipe Detection (Displacement + Velocity + Monotonicity + 1.25s Lockout)
2. High-precision MediaPipe 21-point Hand Skeleton Lines & Joints
3. Open Palm Hold (1.0s) for Music Play/Pause with visual progress ring
4. "Shhh" / Finger-on-Lips Emergency Mute: Index finger to lips instantly mutes all PC audio & pauses media
5. Desk Presence Detection (Auto-Wake & Sleep): Auto-wakes desk on sitting down; sleeps after 3m away
6. 1-Tap Claude Code Approval ([y/N]): Background key injection directly into Claude/Antigravity console buffer
7. Thumbs-Up (👍) Gesture: Give thumbs-up to front camera to approve waiting Claude prompts
8. Dual Camera Lens & Gemini 2.5 Flash Vision Assistant
"""

import sys
import os
import atexit
import signal
import time
import math
import subprocess
import threading
import ctypes
from ctypes import wintypes
import winsound
import json
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
import numpy as np
import cv2
import win32gui
import win32ui
import win32con
import requests

import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

from fibezx_config import (
    DESK_JPG,
    FIBEX_API_URL,
    FIBEX_BRAIN_DIR,
    FIBEX_GOTO_WORK_URL,
    FIBEX_NOTIFY_URL,
    FIBEX_VISION_PORT,
    FIBEX_WORK_URL,
    adb_cmd,
    get_gemini_key,
    save_env_var,
    scrcpy_base_cmd,
)

MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hand_landmarker.task")

WINDOW_TITLE = "FibezXGestureCam"
CAM_W = 320
CAM_H = 240
PORT = FIBEX_VISION_PORT

latest_jpeg = None
jpeg_lock = threading.Lock()
server_running = True
active_camera_id = 1  # 1 = Front, 0 = Back
gestures_enabled = True
cam_switch_lock = threading.Lock()

# Desk Presence State
last_desk_presence_time = time.time()
desk_is_sleeping = False
presence_auto_wake = True
presence_auto_sleep = True

gesture_stats = {
    "status": "IDLE",
    "last_gesture": "None",
    "last_gesture_time": 0.0,
    "total_swipes": 0,
    "mutes": 0,
    "approvals": 0,
    "fps": 0.0,
    "active_camera": 1,
    "gestures_enabled": True,
    "desk_presence": True,
    "desk_sleeping": False
}

HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),        # Thumb
    (0, 5), (5, 6), (6, 7), (7, 8),        # Index
    (5, 9), (9, 10), (10, 11), (11, 12),    # Middle
    (9, 13), (13, 14), (14, 15), (15, 16), # Ring
    (13, 17), (0, 17), (17, 18), (18, 19), (19, 20) # Pinky
]

# ==============================================================================
# WINDOWS CONSOLE BACKGROUND KEY INJECTION (1-TAP CLAUDE CODE APPROVAL)
# ==============================================================================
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
    """Attaches to console of target PID and injects key + Enter directly into stdin."""
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel32.FreeConsole()
    if not kernel32.AttachConsole(pid):
        err = ctypes.get_last_error()
        print(f"[KeyInject] Failed to attach to PID {pid}: error {err}", flush=True)
        return False
    
    try:
        STD_INPUT_HANDLE = -10
        h_in = kernel32.GetStdHandle(STD_INPUT_HANDLE)
        records = (INPUT_RECORD * 4)(
            make_key_event(char, vk, True),
            make_key_event(char, vk, False),
            make_key_event('\r', VK_RETURN, True),
            make_key_event('\r', VK_RETURN, False)
        )
        written = wintypes.DWORD()
        res = kernel32.WriteConsoleInputW(h_in, records, 4, ctypes.byref(written))
        print(f"[KeyInject] Injected '{char}' + Enter into PID {pid}: success={bool(res)}", flush=True)
        return bool(res)
    finally:
        kernel32.FreeConsole()

# ==============================================================================
# ACTIONS: EMERGENCY MUTE, AUTO-WAKE, GESTURE ACTIONS
# ==============================================================================
def trigger_emergency_mute():
    global gesture_stats
    gesture_stats["mutes"] += 1
    gesture_stats["last_gesture"] = "shhh_mute"
    gesture_stats["last_gesture_time"] = time.time()
    print("[GESTURE] 🤫 Shhh! Emergency Mute Triggered -> Muting audio & pausing media", flush=True)
    
    # 1. Windows Master Volume Mute Toggle
    user32 = ctypes.windll.user32
    user32.keybd_event(0xAD, 0, 0, 0)
    user32.keybd_event(0xAD, 0, 2, 0)
    
    # 2. Windows Media Pause
    user32.keybd_event(0xB3, 0, 0, 0)
    user32.keybd_event(0xB3, 0, 2, 0)

    # 3. FibezX / Desk Panel Mute
    try:
        requests.post(FIBEX_API_URL, json={"action": "mute"}, timeout=0.8)
    except Exception:
        pass

    # 4. Feedback Beep & Toast
    try:
        winsound.Beep(440, 120)
    except Exception:
        pass
    try:
        requests.post(FIBEX_NOTIFY_URL, json={"title": "🤫 Shhh Mute", "body": "Emergency Mute Activated! Audio muted & media paused."}, timeout=0.8)
    except Exception:
        pass

def wake_deck():
    print("[PRESENCE] 👤 Sitting down detected! Waking deck & restoring workspace...", flush=True)
    try:
        subprocess.run(adb_cmd("shell", "input", "keyevent", "KEYCODE_WAKEUP"), timeout=2)
        time.sleep(0.1)
        subprocess.run(adb_cmd("shell", "input", "tap", "500", "500"), timeout=2)
        requests.post(FIBEX_GOTO_WORK_URL, timeout=1.0)
    except Exception as e:
        print(f"[WakeDeck Error] {e}", flush=True)

def sleep_deck():
    print("[PRESENCE] 💤 Away from desk for 3m. Putting deck to sleep...", flush=True)
    try:
        subprocess.run(adb_cmd("shell", "input", "keyevent", "KEYCODE_POWER"), timeout=2)
    except Exception as e:
        print(f"[SleepDeck Error] {e}", flush=True)

def trigger_adb_swipe(direction):
    if not gestures_enabled:
        return
    gesture_stats["total_swipes"] += 1
    gesture_stats["last_gesture"] = direction
    gesture_stats["last_gesture_time"] = time.time()
    
    if direction == "left":
        print("[ACCURATE GESTURE] Intentional Wave Left -> Next Deck Page", flush=True)
        try:
            winsound.Beep(1200, 80)
        except Exception:
            pass
        x1, x2 = 900, 300
    else:
        print("[ACCURATE GESTURE] Intentional Wave Right -> Prev Deck Page", flush=True)
        try:
            winsound.Beep(850, 80)
        except Exception:
            pass
        x1, x2 = 300, 900
        
    try:
        subprocess.run(adb_cmd(
            "shell", "input", "swipe",
            str(x1), "100", str(x2), "100", "150"
        ), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print(f"[ADB Error] {e}", flush=True)

def trigger_palm_hold():
    if not gestures_enabled:
        return
    gesture_stats["last_gesture"] = "palm_hold"
    gesture_stats["last_gesture_time"] = time.time()
    print("[ACCURATE GESTURE] Stable Open Palm (1.0s) -> Toggle Play/Pause", flush=True)
    try:
        winsound.Beep(1600, 150)
    except Exception:
        pass
    try:
        requests.post(FIBEX_API_URL, json={"action": "media-play-pause"}, timeout=2)
    except Exception as e:
        print(f"[FibezX API Error] {e}", flush=True)

def trigger_approval(char='y'):
    global gesture_stats
    gesture_stats["approvals"] += 1
    gesture_stats["last_gesture"] = f"approval_{char}"
    gesture_stats["last_gesture_time"] = time.time()
    
    try:
        res = requests.get(FIBEX_WORK_URL, timeout=1.0)
        target_pid = None
        if res.status_code == 200:
            data = res.json()
            waiting = [s for s in data.get('sessions', []) if s.get('status') == 'waiting']
            if waiting:
                target_pid = waiting[0].get('pid')
            elif data.get('sessions'):
                target_pid = data['sessions'][0].get('pid')
        
        if target_pid:
            success = send_key_to_pid(target_pid, char=char, vk=ord(char.upper()))
            if success:
                try:
                    winsound.Beep(980, 140)
                except Exception:
                    pass
                try:
                    subprocess.run(adb_cmd("shell", "cmd", "vibrator", "vibrate", "150"), timeout=1)
                except Exception:
                    pass
                return True, target_pid
    except Exception as e:
        print(f"[Approval Error] {e}", flush=True)
    return False, None

# ==============================================================================
# VISION & CAPTURE WORKER THREAD
# ==============================================================================
class VisionWorker(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.scrcpy_proc = None
        self.hwnd = None

        print("[*] Loading MediaPipe HandLandmarker model...", flush=True)
        base_options = python.BaseOptions(model_asset_path=MODEL_PATH)
        options = vision.HandLandmarkerOptions(
            base_options=base_options,
            num_hands=1,
            min_hand_detection_confidence=0.55,
            min_hand_presence_confidence=0.55,
            min_tracking_confidence=0.55
        )
        self.landmarker = vision.HandLandmarker.create_from_options(options)
        print("[+] MediaPipe HandLandmarker ready!", flush=True)

    def start_scrcpy(self, cam_id):
        self.stop_scrcpy()
        time.sleep(0.4)
        print(f"[*] Launching scrcpy on Camera {cam_id}...", flush=True)
        cmd = scrcpy_base_cmd() + [
            "--video-source=camera", f"--camera-id={cam_id}",
            f"--camera-size={CAM_W}x{CAM_H}", f"--window-title={WINDOW_TITLE}",
            "--window-x=-2000", "--window-y=-2000",
            "--window-width=320", "--window-height=240",
            "--window-borderless", "--no-audio", "--max-fps=30"
        ]
        self.scrcpy_proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        
        self.hwnd = None
        for _ in range(35):
            time.sleep(0.1)
            h = win32gui.FindWindow(None, WINDOW_TITLE)
            if h and win32gui.IsWindow(h):
                self.hwnd = h
                break
        if self.hwnd:
            print(f"[+] Attached to scrcpy window HWND: {self.hwnd}", flush=True)
        else:
            print("[!] Warning: Could not locate scrcpy window HWND", flush=True)

    def stop_scrcpy(self):
        if self.scrcpy_proc:
            try:
                self.scrcpy_proc.terminate()
                self.scrcpy_proc.wait(timeout=2)
            except Exception:
                pass
            self.scrcpy_proc = None
        self.hwnd = None

    def run(self):
        global latest_jpeg, server_running, active_camera_id, gestures_enabled, last_desk_presence_time, desk_is_sleeping
        
        while server_running:
            current_cam = active_camera_id
            self.start_scrcpy(current_cam)

            if not self.hwnd:
                time.sleep(1.0)
                continue

            rect = win32gui.GetClientRect(self.hwnd)
            w = rect[2] - rect[0]
            h = rect[3] - rect[1]
            if w <= 0 or h <= 0:
                time.sleep(0.5)
                continue

            hwndDC = win32gui.GetWindowDC(self.hwnd)
            mfcDC = win32ui.CreateDCFromHandle(hwndDC)
            saveDC = mfcDC.CreateCompatibleDC()
            saveBitMap = win32ui.CreateBitmap()
            saveBitMap.CreateCompatibleBitmap(mfcDC, w, h)
            saveDC.SelectObject(saveBitMap)
            windll = ctypes.windll.user32

            fps_count = 0
            fps_t0 = time.time()
            history = []
            lockout_until = 0.0
            palm_hold_start = None
            palm_lockout_until = 0.0
            shhh_hold_start = None
            shhh_lockout_until = 0.0
            thumbs_hold_start = None
            thumbs_lockout_until = 0.0
            prev_gray = None

            def grab():
                windll.PrintWindow(self.hwnd, saveDC.GetSafeHdc(), 2)
                bmpinfo = saveBitMap.GetInfo()
                bmpstr = saveBitMap.GetBitmapBits(True)
                img = np.frombuffer(bmpstr, dtype=np.uint8).reshape((bmpinfo['bmHeight'], bmpinfo['bmWidth'], 4))
                cropped = img[30:h-10, 10:w-10]
                if cropped.size == 0:
                    return None
                return cv2.cvtColor(cropped, cv2.COLOR_BGRA2BGR)

            try:
                while server_running and (active_camera_id == current_cam):
                    frame = grab()
                    if frame is None:
                        time.sleep(0.03)
                        continue

                    display = cv2.resize(frame, (320, 240))
                    now = time.time()
                    
                    if current_cam == 0:
                        # Back Camera (Desk View)
                        cv2.rectangle(display, (0, 0), (320, 24), (20, 24, 33), -1)
                        cv2.circle(display, (12, 12), 4, (0, 200, 255), -1)
                        cv2.putText(display, f"DESK LENS (BACK) | {gesture_stats['fps']} FPS", (24, 16),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 240, 255), 1)
                        cv2.imwrite(DESK_JPG, display, [int(cv2.IMWRITE_JPEG_QUALITY), 95])

                    else:
                        # Front Camera: High-Accuracy MediaPipe Hand Tracking & Presence
                        rgb = cv2.cvtColor(display, cv2.COLOR_BGR2RGB)
                        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                        result = self.landmarker.detect(mp_image)

                        hand_present = len(result.hand_landmarks) > 0

                        # --- DESK PRESENCE DETECTION ---
                        has_presence = hand_present
                        cur_gray = cv2.cvtColor(display, cv2.COLOR_BGR2GRAY)
                        if prev_gray is not None:
                            diff = cv2.absdiff(cur_gray, prev_gray)
                            motion_score = np.mean(diff)
                            if motion_score > 6.0:  # Human motion detected at desk
                                has_presence = True
                        prev_gray = cur_gray

                        if has_presence:
                            last_desk_presence_time = now
                            if desk_is_sleeping and presence_auto_wake:
                                desk_is_sleeping = False
                                threading.Thread(target=wake_deck, daemon=True).start()
                        elif (now - last_desk_presence_time > 180) and not desk_is_sleeping and presence_auto_sleep:
                            desk_is_sleeping = True
                            threading.Thread(target=sleep_deck, daemon=True).start()

                        gesture_stats["desk_presence"] = has_presence or (now - last_desk_presence_time < 30)
                        gesture_stats["desk_sleeping"] = desk_is_sleeping

                        if hand_present:
                            landmarks = result.hand_landmarks[0]
                            pts = [(int(lm.x * 320), int(lm.y * 240)) for lm in landmarks]

                            # 1. DRAW SKELETON CONNECTION LINES
                            line_color = (255, 220, 0) if gestures_enabled else (120, 120, 120)
                            for conn in HAND_CONNECTIONS:
                                cv2.line(display, pts[conn[0]], pts[conn[1]], line_color, 2)

                            # 2. DRAW JOINTS & FINGERTIPS
                            for idx, pt in enumerate(pts):
                                if idx in [4, 8, 12, 16, 20]:
                                    cv2.circle(display, pt, 5, (0, 0, 255), -1)
                                    cv2.circle(display, pt, 2, (255, 255, 255), -1)
                                elif idx == 0:
                                    cv2.circle(display, pt, 5, (0, 255, 0), -1)
                                else:
                                    cv2.circle(display, pt, 3, (0, 255, 255), -1)

                            # 3. GESTURE RECOGNITION
                            palm_x = (landmarks[0].x + landmarks[5].x + landmarks[17].x) / 3.0
                            palm_y = (landmarks[0].y + landmarks[5].y + landmarks[17].y) / 3.0
                            hand_size = math.sqrt((landmarks[12].x - landmarks[0].x)**2 + (landmarks[12].y - landmarks[0].y)**2)

                            if 0.16 <= hand_size <= 0.85 and gestures_enabled:
                                history.append((now, palm_x, palm_y))
                                history = [h for h in history if now - h[0] <= 0.35]

                                # --- A. "SHHH" / FINGER-ON-LIPS EMERGENCY MUTE ---
                                index_upright = (landmarks[8].y < landmarks[6].y < landmarks[5].y)
                                index_vertical = abs(landmarks[8].x - landmarks[6].x) < 0.14
                                middle_curled = (landmarks[12].y > landmarks[10].y) or (landmarks[12].y > landmarks[9].y)
                                ring_curled = (landmarks[16].y > landmarks[14].y) or (landmarks[16].y > landmarks[13].y)
                                pinky_curled = (landmarks[20].y > landmarks[18].y) or (landmarks[20].y > landmarks[17].y)
                                is_shhh = index_upright and index_vertical and middle_curled and ring_curled and pinky_curled and (landmarks[8].y < 0.75)

                                if is_shhh and (now > shhh_lockout_until):
                                    if shhh_hold_start is None:
                                        shhh_hold_start = now
                                    elif now - shhh_hold_start >= 0.35:
                                        shhh_lockout_until = now + 2.5
                                        shhh_hold_start = None
                                        trigger_emergency_mute()
                                else:
                                    shhh_hold_start = None

                                if shhh_hold_start and (now - shhh_hold_start > 0.08):
                                    cv2.circle(display, pts[8], 18, (0, 0, 255), 2)
                                    cv2.putText(display, "SHHH (MUTING)...", (max(10, pts[8][0] - 50), max(20, pts[8][1] - 22)),
                                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 0, 255), 2)

                                # --- B. THUMBS-UP (👍) 1-TAP APPROVAL ---
                                thumb_up = (landmarks[4].y < landmarks[3].y < landmarks[2].y) and (landmarks[4].y < landmarks[5].y)
                                index_curled = (landmarks[8].y > landmarks[6].y)
                                is_thumbs_up = thumb_up and index_curled and middle_curled and ring_curled and pinky_curled

                                if is_thumbs_up and (now > thumbs_lockout_until):
                                    if thumbs_hold_start is None:
                                        thumbs_hold_start = now
                                    elif now - thumbs_hold_start >= 0.5:
                                        thumbs_lockout_until = now + 2.0
                                        thumbs_hold_start = None
                                        print("[GESTURE] 👍 Thumbs Up Detected -> Approving waiting prompt!", flush=True)
                                        trigger_approval('y')
                                else:
                                    thumbs_hold_start = None

                                if thumbs_hold_start and (now - thumbs_hold_start > 0.1):
                                    cv2.circle(display, pts[4], 18, (0, 255, 0), 2)
                                    cv2.putText(display, "APPROVING [y]...", (max(10, pts[4][0] - 50), max(20, pts[4][1] - 22)),
                                                cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 0), 2)

                                # --- C. SWIPE DETECTION STATE MACHINE ---
                                if now > lockout_until and len(history) >= 5:
                                    t_start, x_start, y_start = history[0]
                                    t_end, x_end, y_end = history[-1]
                                    dt = t_end - t_start

                                    if dt >= 0.12:
                                        dx_total = x_end - x_start
                                        dy_total = abs(y_end - y_start)
                                        vx = dx_total / dt

                                        if abs(dx_total) > dy_total * 1.5 and abs(dx_total) >= 0.22 and abs(vx) >= 0.60:
                                            steps_in_dir = 0
                                            for i in range(len(history) - 1):
                                                step = history[i+1][1] - history[i][1]
                                                if (dx_total > 0 and step > 0) or (dx_total < 0 and step < 0):
                                                    steps_in_dir += 1
                                            ratio = steps_in_dir / (len(history) - 1)

                                            if ratio >= 0.65:
                                                lockout_until = now + 1.25
                                                history.clear()
                                                if dx_total < 0:
                                                    trigger_adb_swipe("left")
                                                else:
                                                    trigger_adb_swipe("right")

                                # --- D. OPEN PALM HOLD (PLAY/PAUSE) ---
                                index_open = landmarks[8].y < landmarks[6].y
                                middle_open = landmarks[12].y < landmarks[10].y
                                ring_open = landmarks[16].y < landmarks[14].y
                                pinky_open = landmarks[20].y < landmarks[18].y
                                is_open_palm = (index_open and middle_open and ring_open and pinky_open)

                                recent_vx = abs(history[-1][1] - history[0][1]) if len(history) >= 4 else 1.0

                                if is_open_palm and recent_vx < 0.05 and (now > palm_lockout_until):
                                    if palm_hold_start is None:
                                        palm_hold_start = now
                                    elif now - palm_hold_start >= 1.0:
                                        palm_lockout_until = now + 2.0
                                        palm_hold_start = None
                                        trigger_palm_hold()
                                else:
                                    palm_hold_start = None

                                if palm_hold_start and (now - palm_hold_start > 0.2):
                                    progress = min(1.0, (now - palm_hold_start) / 1.0)
                                    center_pt = pts[9]
                                    cv2.circle(display, center_pt, 22, (50, 50, 50), 3)
                                    cv2.ellipse(display, center_pt, (22, 22), -90, 0, int(progress * 360), (0, 255, 255), 4)

                        else:
                            history.clear()
                            palm_hold_start = None
                            shhh_hold_start = None
                            thumbs_hold_start = None

                        # Top HUD overlay
                        status_text = "RADAR: ACTIVE" if gestures_enabled else "RADAR: PAUSED"
                        hud_bg = (20, 24, 33) if gestures_enabled else (15, 18, 50)
                        cv2.rectangle(display, (0, 0), (320, 24), hud_bg, -1)
                        dot_col = (0, 255, 0) if gestures_enabled else (0, 165, 255)
                        cv2.circle(display, (12, 12), 4, dot_col, -1)
                        cv2.putText(display, f"{status_text} | {gesture_stats['fps']} FPS", (24, 16),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 240, 255), 1)

                    fps_count += 1
                    if now - fps_t0 >= 1.0:
                        gesture_stats["fps"] = round(fps_count / (now - fps_t0), 1)
                        fps_count = 0
                        fps_t0 = now

                    _, buf = cv2.imencode('.jpg', display, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
                    with jpeg_lock:
                        latest_jpeg = buf.tobytes()

            finally:
                try:
                    win32gui.ReleaseDC(self.hwnd, hwndDC)
                    mfcDC.DeleteDC()
                    saveDC.DeleteDC()
                    win32gui.DeleteObject(saveBitMap.GetHandle())
                except Exception:
                    pass
                self.stop_scrcpy()

# ==============================================================================
# HTTP API SERVER
# ==============================================================================
class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True

class VisionHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_cors_headers()
        self.end_headers()

    def do_GET(self):
        global latest_jpeg, gestures_enabled, last_desk_presence_time, desk_is_sleeping
        if self.path.startswith("/frame.jpg"):
            with jpeg_lock:
                frame = latest_jpeg
            if frame:
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(frame)))
                self.send_cors_headers()
                self.end_headers()
                self.wfile.write(frame)
            else:
                self.send_response(503)
                self.send_cors_headers()
                self.end_headers()

        elif self.path.startswith("/desk.jpg"):
            if os.path.exists(DESK_JPG):
                with open(DESK_JPG, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.send_cors_headers()
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_response(404)
                self.send_cors_headers()
                self.end_headers()

        elif self.path == "/status":
            gesture_stats["gestures_enabled"] = gestures_enabled
            gesture_stats["desk_presence"] = (time.time() - last_desk_presence_time < 30)
            gesture_stats["desk_sleeping"] = desk_is_sleeping
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps(gesture_stats).encode('utf-8'))

        elif self.path == "/presence_status":
            info = {
                "presence": (time.time() - last_desk_presence_time < 30),
                "seconds_since_presence": round(time.time() - last_desk_presence_time, 1),
                "sleeping": desk_is_sleeping,
                "auto_wake": presence_auto_wake,
                "auto_sleep": presence_auto_sleep
            }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps(info).encode('utf-8'))

        else:
            self.send_response(404)
            self.send_cors_headers()
            self.end_headers()

    def do_POST(self):
        global active_camera_id, gestures_enabled

        if self.path == "/toggle_gestures":
            gestures_enabled = not gestures_enabled
            gesture_stats["gestures_enabled"] = gestures_enabled
            state_str = "ENABLED" if gestures_enabled else "PAUSED"
            print(f"[*] Air Gestures {state_str}!", flush=True)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"gestures_enabled": gestures_enabled}).encode('utf-8'))

        elif self.path == "/approve_session":
            # 1-TAP CLAUDE CODE APPROVAL
            try:
                length = int(self.headers.get('Content-Length', 0))
                body = json.loads(self.rfile.read(length)) if length > 0 else {}
                char = body.get('char', 'y')
                
                success, pid = trigger_approval(char=char)
                if success:
                    self.send_response(200)
                    self.send_cors_headers()
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"status": "approved", "pid": pid, "char": char}).encode('utf-8'))
                else:
                    self.send_response(400)
                    self.send_cors_headers()
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"status": "error", "message": "No waiting session found or injection failed"}).encode('utf-8'))
            except Exception as e:
                self.send_response(500)
                self.send_cors_headers()
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode('utf-8'))

        elif self.path == "/emergency_mute":
            trigger_emergency_mute()
            self.send_response(200)
            self.send_cors_headers()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "muted"}).encode('utf-8'))

        elif self.path == "/toggle_cam":
            with cam_switch_lock:
                active_camera_id = 0 if active_camera_id == 1 else 1
            print(f"[*] Toggled active live camera to: Camera {active_camera_id}", flush=True)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(json.dumps({"active_camera": active_camera_id}).encode('utf-8'))

        elif self.path == "/snap_desk":
            print("[*] Snapping Desk with Back Camera...", flush=True)
            mkv = os.path.join(FIBEX_BRAIN_DIR, "temp_desk.mkv")
            with cam_switch_lock:
                cmd0 = scrcpy_base_cmd() + [
                    "--video-source=camera", "--camera-id=0",
                    "--camera-size=1280x720", f"--record={mkv}",
                    "--record-format=mkv", "--time-limit=2", "--no-playback"
                ]
                subprocess.run(cmd0, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

            if os.path.exists(mkv):
                cap = cv2.VideoCapture(mkv)
                ret, frame = cap.read()
                if ret:
                    cv2.imwrite(DESK_JPG, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
                    print("[+] Desk snapshot updated!", flush=True)
                cap.release()
                try:
                    os.remove(mkv)
                except Exception:
                    pass
            self.send_response(200)
            self.send_cors_headers()
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"status": "snapped"}).encode('utf-8'))

        elif self.path == "/swipe_next":
            trigger_adb_swipe("left")
            self.send_response(200)
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')

        elif self.path == "/swipe_prev":
            trigger_adb_swipe("right")
            self.send_response(200)
            self.send_cors_headers()
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')

        elif self.path == "/ask_gemini":
            length = int(self.headers.get('Content-Length', 0))
            body = json.loads(self.rfile.read(length)) if length > 0 else {}
            prompt = body.get("prompt", "Analyze what is shown on this desk.")

            key = get_gemini_key()
            if not key:
                self.send_response(200)
                self.send_cors_headers()
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": "KEY_MISSING"}).encode('utf-8'))
                return

            if not os.path.exists(DESK_JPG):
                self.send_response(200)
                self.send_cors_headers()
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": "No desk snapshot available yet"}).encode('utf-8'))
                return

            import base64
            with open(DESK_JPG, "rb") as f:
                b64_img = base64.b64encode(f.read()).decode('utf-8')

            url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={key}"
            payload = {
                "contents": [{
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "image/jpeg", "data": b64_img}}
                    ]
                }],
                "generationConfig": {"temperature": 0.2, "maxOutputTokens": 800}
            }
            try:
                res = requests.post(url, json=payload, timeout=25)
                res_data = res.json()
                if "candidates" in res_data and len(res_data["candidates"]) > 0:
                    text_resp = res_data["candidates"][0]["content"]["parts"][0]["text"]
                    self.send_response(200)
                    self.send_cors_headers()
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"answer": text_resp}).encode('utf-8'))
                else:
                    self.send_response(200)
                    self.send_cors_headers()
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(json.dumps({"error": "Gemini API error", "raw": str(res_data)}).encode('utf-8'))
            except Exception as e:
                self.send_response(500)
                self.send_cors_headers()
                self.end_headers()
                self.wfile.write(json.dumps({"error": str(e)}).encode('utf-8'))

        elif self.path == "/save_key":
            length = int(self.headers.get('Content-Length', 0))
            body = json.loads(self.rfile.read(length)) if length > 0 else {}
            key = body.get("key", "").strip()
            if key:
                save_env_var("GEMINI_API_KEY", key)
                self.send_response(200)
                self.send_cors_headers()
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"status": "saved"}).encode('utf-8'))
            else:
                self.send_response(400)
                self.send_cors_headers()
                self.end_headers()
                self.wfile.write(json.dumps({"error": "Empty key"}).encode('utf-8'))

        else:
            self.send_response(404)
            self.send_cors_headers()
            self.end_headers()

def main():
    print(f"[*] Starting MediaPipe Vision Worker on Camera {active_camera_id}...", flush=True)
    worker = VisionWorker()
    worker.start()

    server = ThreadedHTTPServer(("0.0.0.0", PORT), VisionHandler)
    print(f"[+] Server ready on port {PORT}!", flush=True)

    try:
        subprocess.run(adb_cmd("reverse", f"tcp:{PORT}", f"tcp:{PORT}"), check=True)
        print(f"[+] ADB Reverse established: tcp:{PORT} -> tcp:{PORT}", flush=True)
    except Exception as e:
        print(f"[!] Warning: ADB reverse failed: {e}", flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        global server_running
        server_running = False
        server.server_close()
        worker.stop_scrcpy()

if __name__ == "__main__":
    main()
