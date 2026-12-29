"""
FibezX Air Gestures Daemon
Controls FibezX desk panel pages and media using hand waves detected via Android front camera.
"""

import sys
import os
import atexit
import signal
import time
import argparse
import subprocess
import threading
import ctypes
import winsound
import numpy as np
import cv2
import win32gui
import win32ui
import win32con
import requests

from fibezx_config import (
    FIBEX_API_URL,
    adb_cmd,
    scrcpy_base_cmd,
)

LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gesture_daemon.log")

WINDOW_TITLE = "FibezXAirGesture"
CAM_W = 320
CAM_H = 240

class GestureDaemon:
    def __init__(self, preview=False, sensitivity=1.0):
        self.preview = preview
        self.sensitivity = sensitivity
        self.running = False
        self.scrcpy_proc = None
        self.hwnd = None
        
        # Gesture tracking state
        self.dx_history = []
        self.dy_history = []
        self.last_gesture_time = 0.0
        self.cooldown = 0.9  # Seconds between swipe triggers
        
        # Palm hold state
        self.palm_hold_start = None
        self.palm_cooldown = 2.0
        self.last_palm_time = 0.0

        # Register exit handler
        atexit.register(self.cleanup_scrcpy)
        try:
            signal.signal(signal.SIGTERM, self._sig_handler)
            signal.signal(signal.SIGINT, self._sig_handler)
        except Exception:
            pass

    def _sig_handler(self, signum, frame):
        self.running = False
        self.cleanup_scrcpy()
        sys.exit(0)

    def cleanup_scrcpy(self):
        if self.scrcpy_proc:
            try:
                self.scrcpy_proc.kill()
                self.scrcpy_proc.wait(timeout=1)
            except Exception:
                pass
            self.scrcpy_proc = None

    def trigger_swipe(self, direction):
        now = time.time()
        if now - self.last_gesture_time < self.cooldown:
            return
        
        self.last_gesture_time = now
        self.dx_history.clear()
        self.dy_history.clear()
        
        if direction == "left":
            # Hand waved to the left -> Flip to Next Page
            print("\n👋 [GESTURE] Wave Left Detected -> Flipping to NEXT Page", flush=True)
            try:
                winsound.Beep(1200, 80)
            except Exception:
                pass
            threading.Thread(target=self._run_adb_swipe, args=(900, 300), daemon=True).start()

        elif direction == "right":
            # Hand waved to the right -> Flip to Prev Page
            print("\n👋 [GESTURE] Wave Right Detected -> Flipping to PREVIOUS Page", flush=True)
            try:
                winsound.Beep(850, 80)
            except Exception:
                pass
            threading.Thread(target=self._run_adb_swipe, args=(300, 900), daemon=True).start()

    def trigger_palm_hold(self):
        now = time.time()
        if now - self.last_palm_time < self.palm_cooldown:
            return
        
        self.last_palm_time = now
        print("\n✋ [GESTURE] Palm Hold Detected -> Toggling Play/Pause", flush=True)
        try:
            winsound.Beep(1600, 150)
        except Exception:
            pass
        
        threading.Thread(target=self._toggle_playback, daemon=True).start()

    def _run_adb_swipe(self, x1, x2):
        try:
            subprocess.run(adb_cmd(
                "shell", "input", "swipe",
                str(x1), "100", str(x2), "100", "150"
            ), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            print(f"[ADB Error] {e}", flush=True)

    def _toggle_playback(self):
        try:
            requests.post(FIBEX_API_URL, json={"action": "media-play-pause"}, timeout=2)
        except Exception as e:
            print(f"[FibezX API Error] {e}", flush=True)

    def start_scrcpy(self):
        print(f"[*] Starting scrcpy camera stream (Camera 1 / Front)...", flush=True)
        win_x = "100" if self.preview else "-2000"
        win_y = "100" if self.preview else "-2000"

        cmd = scrcpy_base_cmd() + [
            "--video-source=camera",
            "--camera-id=1",
            "--camera-size=640x480",
            "--camera-fps=30",
            f"--window-title={WINDOW_TITLE}",
            f"--window-width={CAM_W}",
            f"--window-height={CAM_H}",
            f"--window-x={win_x}",
            f"--window-y={win_y}",
            "--no-audio"
        ]

        self.scrcpy_proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL
        )

        for _ in range(35):
            time.sleep(0.2)
            hwnd = win32gui.FindWindow(None, WINDOW_TITLE)
            if hwnd:
                self.hwnd = hwnd
                print(f"[+] Found scrcpy window HWND: {hwnd}", flush=True)
                return True
        print("[-] Failed to find scrcpy window!", flush=True)
        return False

    def run(self):
        if not self.start_scrcpy():
            return

        self.running = True
        print("[+] Air Gesture Daemon is ACTIVE!", flush=True)
        print("    - Wave Left: Next Deck Page", flush=True)
        print("    - Wave Right: Previous Deck Page", flush=True)
        print("    - Hold Open Palm for 1s: Play/Pause Music", flush=True)
        if self.preview:
            print("    - Live preview window is visible. Press 'q' on preview to quit.", flush=True)
        else:
            print("    - Running offscreen in background.", flush=True)

        rect = win32gui.GetWindowRect(self.hwnd)
        w = rect[2] - rect[0]
        h = rect[3] - rect[1]
        
        hwndDC = win32gui.GetWindowDC(self.hwnd)
        mfcDC = win32ui.CreateDCFromHandle(hwndDC)
        saveDC = mfcDC.CreateCompatibleDC()
        saveBitMap = win32ui.CreateBitmap()
        saveBitMap.CreateCompatibleBitmap(mfcDC, w, h)
        saveDC.SelectObject(saveBitMap)
        windll = ctypes.windll.user32
        hdc = saveDC.GetSafeHdc()

        def grab_frame():
            windll.PrintWindow(self.hwnd, hdc, 2)
            bmpinfo = saveBitMap.GetInfo()
            bmpstr = saveBitMap.GetBitmapBits(True)
            img = np.frombuffer(bmpstr, dtype=np.uint8).reshape((bmpinfo['bmHeight'], bmpinfo['bmWidth'], 4))
            cropped = img[30:h-10, 10:w-10]
            if cropped.size == 0:
                return None, None
            gray = cv2.cvtColor(cropped, cv2.COLOR_BGRA2GRAY)
            small_gray = cv2.resize(gray, (160, 120))
            return cropped, small_gray

        _, prev_gray = grab_frame()
        while prev_gray is None and self.running:
            time.sleep(0.1)
            _, prev_gray = grab_frame()

        swipe_threshold = 28.0 / self.sensitivity
        
        try:
            while self.running:
                t_start = time.time()
                orig_color, curr_gray = grab_frame()
                if curr_gray is None:
                    time.sleep(0.03)
                    continue

                # Compute Farneback Optical Flow
                flow = cv2.calcOpticalFlowFarneback(
                    prev_gray, curr_gray, None,
                    pyr_scale=0.5, levels=3, winsize=15,
                    iterations=3, poly_n=5, poly_sigma=1.2, flags=0
                )

                mag, ang = cv2.cartToPolar(flow[..., 0], flow[..., 1])
                
                motion_pixels = mag > 2.0
                num_motion = np.count_nonzero(motion_pixels)
                motion_ratio = num_motion / float(curr_gray.size)

                # Palm hold logic: steady presence (>12% frame covered, low motion)
                if motion_ratio > 0.12 and np.mean(mag) < 1.2:
                    if self.palm_hold_start is None:
                        self.palm_hold_start = time.time()
                    elif time.time() - self.palm_hold_start >= 0.8:
                        self.trigger_palm_hold()
                        self.palm_hold_start = None
                else:
                    self.palm_hold_start = None

                # Swipe gesture logic: significant horizontal motion
                if motion_ratio > 0.06:
                    flow_x = flow[..., 0][motion_pixels]
                    flow_y = flow[..., 1][motion_pixels]
                    mean_dx = np.mean(flow_x)
                    mean_dy = np.mean(flow_y)

                    if abs(mean_dx) > abs(mean_dy) * 1.2 and abs(mean_dx) > 1.8:
                        self.dx_history.append(mean_dx)
                    else:
                        self.dx_history.append(0.0)
                else:
                    self.dx_history.append(0.0)

                if len(self.dx_history) > 6:
                    self.dx_history.pop(0)

                accum_dx = sum(self.dx_history)

                if accum_dx < -swipe_threshold:
                    self.trigger_swipe("left")
                elif accum_dx > swipe_threshold:
                    self.trigger_swipe("right")

                if self.preview:
                    preview_img = cv2.cvtColor(orig_color, cv2.COLOR_BGRA2BGR)
                    color = (0, 255, 0) if abs(accum_dx) > swipe_threshold else (200, 200, 200)
                    cv2.putText(preview_img, f"Flow DX: {accum_dx:+.1f}", (15, 30),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2)
                    
                    if time.time() - self.last_gesture_time < 0.5:
                        cv2.putText(preview_img, "SWIPE TRIGGERED!", (15, 60),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
                    elif self.palm_hold_start and (time.time() - self.palm_hold_start > 0.3):
                        cv2.putText(preview_img, "PALM HOLD...", (15, 60),
                                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 100, 0), 2)

                    cv2.imshow("FibezX Air Gestures Preview", preview_img)
                    if cv2.waitKey(1) & 0xFF == ord('q'):
                        print("[*] Quitting preview...", flush=True)
                        break

                prev_gray = curr_gray

                elapsed = time.time() - t_start
                if elapsed < 0.033:
                    time.sleep(0.033 - elapsed)

        except KeyboardInterrupt:
            print("\n[*] Stopping Air Gesture Daemon...", flush=True)
        finally:
            self.stop(saveBitMap, saveDC, mfcDC, hwndDC)

    def stop(self, saveBitMap, saveDC, mfcDC, hwndDC):
        self.running = False
        try:
            win32gui.DeleteObject(saveBitMap.GetHandle())
            saveDC.DeleteDC()
            mfcDC.DeleteDC()
            win32gui.ReleaseDC(self.hwnd, hwndDC)
        except Exception:
            pass

        if self.preview:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass

        self.cleanup_scrcpy()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FibezX Air Gesture Daemon")
    parser.add_argument("--preview", action="store_true", help="Display live visual preview window with motion vectors")
    parser.add_argument("--sensitivity", type=float, default=1.0, help="Gesture sensitivity multiplier (default 1.0)")
    parser.add_argument("--log", action="store_true", help="Log output to file")
    args = parser.parse_args()

    if args.log:
        log_fp = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
        sys.stdout = log_fp
        sys.stderr = log_fp

    daemon = GestureDaemon(preview=args.preview, sensitivity=args.sensitivity)
    daemon.run()
