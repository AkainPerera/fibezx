"""
FibezX Desk Lens - Gemini Visual Assistant
Captures snapshots from the desk camera and queries Gemini 2.5 Flash for instant problem-solving, code debugging, OCR, or hardware part identification.
"""

import sys
import os
import argparse
import subprocess
import time
import json
import cv2
import requests
import pyperclip

from fibezx_config import (
    FIBEX_NOTIFY_URL,
    get_gemini_key,
    scrcpy_base_cmd,
)

CONFIG_PATH = os.path.expandvars(os.environ.get("FIBEX_CONFIG_PATH", r"%APPDATA%\FibezX\config.json"))

def capture_camera_snapshot(camera_id=0, out_path="desk_snapshot_latest.jpg"):
    temp_mkv = os.path.join(os.path.dirname(os.path.abspath(out_path)), "temp_cam.mkv")
    
    cmd = scrcpy_base_cmd() + [
        "--video-source=camera",
        f"--camera-id={camera_id}",
        "--camera-size=1920x1080",
        f"--record={temp_mkv}",
        "--record-format=mkv",
        "--time-limit=2",
        "--no-playback"
    ]
    
    print(f"[*] Capturing snapshot from Camera {camera_id}...")
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    
    if not os.path.exists(temp_mkv):
        print("[-] Failed to record snapshot video container.")
        return None
        
    cap = cv2.VideoCapture(temp_mkv)
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    success = False
    frame = None
    
    # Grab middle frame for maximum exposure/focus settling
    for _ in range(max(1, total_frames // 2)):
        success, frame = cap.read()
        
    cap.release()
    try:
        os.remove(temp_mkv)
    except Exception:
        pass
        
    if success and frame is not None:
        cv2.imwrite(out_path, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 95])
        print(f"[+] Snapshot saved to: {out_path} ({frame.shape[1]}x{frame.shape[0]})")
        return out_path
    else:
        print("[-] Could not extract frame from camera capture.")
        return None

def push_fibezx_notification(title, text, level="ok"):
    try:
        requests.post(FIBEX_NOTIFY_URL, json={
            "title": title,
            "text": text[:120],
            "level": level,
            "wake": True
        }, timeout=2)
    except Exception:
        pass

def main():
    parser = argparse.ArgumentParser(description="FibezX Desk Lens - Gemini Visual Assistant")
    parser.add_argument("--camera", type=int, default=0, help="Camera ID (0: Desk / Back, 1: Front)")
    parser.add_argument("--prompt", type=str, default="Solve the problem or analyze whatever is placed on this desk. If math or physics, show concise step-by-step logic. If code or schematics, explain clearly.", help="Prompt for Gemini")
    parser.add_argument("--key", type=str, default=None, help="Gemini API Key")
    parser.add_argument("--image", type=str, default=None, help="Existing image file path (skips camera capture)")
    args = parser.parse_args()

    # Step 1: Capture or locate image
    if args.image and os.path.exists(args.image):
        img_path = args.image
        print(f"[*] Using provided image: {img_path}")
    else:
        out_jpg = os.path.join(os.path.dirname(os.path.abspath(__file__)), "desk_snapshot_latest.jpg")
        img_path = capture_camera_snapshot(camera_id=args.camera, out_path=out_jpg)
        if not img_path:
            sys.exit(1)

    # Step 2: Check API key
    api_key = get_gemini_key(args.key)
    if not api_key:
        print("\n" + "="*60)
        print("💡 GEMINI API KEY REQUIRED FOR LIVE VISION REASONING")
        print("="*60)
        print("Snapshot successfully captured and ready at:")
        print(f"  {img_path}")
        print("\nTo activate instant Gemini answers:")
        print("  1. Get a free API key at: https://aistudio.google.com/apikey")
        print("  2. Set it in your terminal:")
        print("     $env:GEMINI_API_KEY='your_api_key_here'")
        print("     or save it in your local .env file")
        print("  3. Run this command again!")
        print("="*60)
        push_fibezx_notification("Gemini Lens", "Snapshot saved! Set GEMINI_API_KEY to activate AI answers.", "warn")
        sys.exit(0)

    # Step 3: Query Gemini Vision
    print(f"\n🧠 Sending snapshot to Gemini 2.5 Flash...")
    print(f"📝 Prompt: {args.prompt}")

    try:
        from google import genai
        from google.genai import types
        from PIL import Image

        client = genai.Client(api_key=api_key)
        pil_img = Image.open(img_path)

        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=[pil_img, args.prompt]
        )

        answer = response.text
        print("\n" + "="*60)
        print("✨ GEMINI ANSWER:")
        print("="*60)
        print(answer)
        print("="*60)

        # Copy to clipboard
        try:
            pyperclip.copy(answer)
            print("[+] Answer copied to Windows Clipboard!")
        except Exception:
            pass

        # Push notification to FibezX panel
        first_line = answer.strip().split("\n")[0].replace("#", "").strip()
        push_fibezx_notification("Gemini Desk Answer", first_line[:100], "ok")

    except Exception as e:
        print(f"[-] Gemini API Error: {e}")
        # Try fallback using google.generativeai
        try:
            import google.generativeai as gai
            gai.configure(api_key=api_key)
            model = gai.GenerativeModel('gemini-1.5-flash')
            from PIL import Image
            pil_img = Image.open(img_path)
            res = model.generate_content([pil_img, args.prompt])
            print("\n✨ GEMINI (Fallback 1.5):")
            print(res.text)
            push_fibezx_notification("Gemini Desk Answer", res.text.strip().split("\n")[0][:100], "ok")
        except Exception as e2:
            print(f"[-] Fallback error: {e2}")

if __name__ == "__main__":
    main()
