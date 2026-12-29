# FibezX — Android Camera Vision, Air Gestures & Desk Control Suite

**FibezX** turns an Android phone camera (via `scrcpy` + `adb`) into a low-latency Windows desk automation controller, MediaPipe hand-skeleton radar, Gemini 2.5 Flash visual assistant, and HTML desk widget suite.

## Features
- **MediaPipe Vision Server (`vision_server.py`)**: 21-point hand skeleton tracking (`hand_landmarker.task`), intentional horizontal air-swipe page flipping, open-palm hold media play/pause, "Shhh" finger-to-lips emergency system mute, thumbs-up (`👍`) 1-tap terminal confirmation (`[y/N]`), desk presence auto-wake/sleep, and HTTP endpoints on port `8780` (`adb reverse`).
- **Optical-Flow Air Gesture Daemon (`gesture_daemon.py`)**: Lightweight Farneback optical-flow daemon for swipe & palm-hold gestures (`toggle_gestures.py` starts/stops it cleanly).
- **Gemini Desk Lens (`desk_gemini_vision.py`)**: Captures a 1080p rear-camera desk snapshot and queries Gemini 2.5 Flash, copying the result to clipboard and sending a panel notification.
- **Desk HTML Widgets**:
  - `vision_radar_widget.html`: Dual live radar + desk snapshot feed with gesture toggles and Gemini Q&A modal.
  - `sessions_widget.html`: Live AI coding session monitor with 1-tap `[y/N]` terminal approval and presence indicator.
  - `lyrics_widget.html`: Synced LRC lyrics viewer (`lrclib.net`) driven by the `window.fibezx` (or `window.phonebox`) state bridge.

## Setup
1. Install Python dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Copy `.env.example` to `.env` and fill in your `ADB_PATH`, `SCRCPY_PATH`, optional `DEVICE_SERIAL`, and `GEMINI_API_KEY`.
3. Connect an Android device with USB debugging enabled and run:
   ```bash
   python vision_server.py
   ```
