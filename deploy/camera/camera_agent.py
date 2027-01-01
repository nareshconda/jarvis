"""A USB camera for Jarvis: a live picture, and a one-minute recording when something moves while the alarm is on.

It runs next to the Jarvis server, listens only on that machine, and asks for JARVIS_CAMERA_TOKEN every time.
    python3 -m venv .venv && .venv/bin/pip install flask opencv-python-headless requests python-dotenv
    .venv/bin/python camera_agent.py
"""
import datetime
import hmac
import os
import sys
import threading
import time

import cv2
import requests
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request

HERE = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.getenv("JARVIS_ENV_FILE") or os.path.join(HERE, "..", "..", ".env"), interpolate=False)
TOKEN = os.getenv("JARVIS_CAMERA_TOKEN", "")
JARVIS = os.getenv("CAMERA_JARVIS_URL") or f"http://127.0.0.1:{os.getenv('JARVIS_HTTP_PORT') or 5006}"
CAMERA = int(os.getenv("CAMERA_INDEX") or 0)
BIND, PORT = os.getenv("CAMERA_BIND") or "127.0.0.1", int(os.getenv("CAMERA_PORT") or 5050)
FOLDER = os.getenv("CAMERA_RECORDINGS") or os.path.join(HERE, "recordings")
RECORD_SECONDS, MOVED = 60, 800                              # how long a recording is, and how many pixels must change

app = Flask(__name__)
now = {"frame": None, "on": False}


def tell_jarvis():
    try:
        requests.post(f"{JARVIS}/api/surveillance/trigger", headers={"X-Camera-Token": TOKEN}, timeout=5).raise_for_status()
    except requests.RequestException as e:
        print(f"[camera] couldn't tell Jarvis ({type(e).__name__})", flush=True)


def something_moved(a, b):
    grey = cv2.GaussianBlur(cv2.cvtColor(cv2.absdiff(a, b), cv2.COLOR_BGR2GRAY), (5, 5), 0)
    _, sharp = cv2.threshold(grey, 25, 255, cv2.THRESH_BINARY)
    shapes, _ = cv2.findContours(cv2.dilate(sharp, None, iterations=3), cv2.RETR_TREE, cv2.CHAIN_APPROX_SIMPLE)
    return any(cv2.contourArea(s) > MOVED for s in shapes)


def watch():
    os.makedirs(FOLDER, mode=0o700, exist_ok=True)
    cam = cv2.VideoCapture(CAMERA)
    cam.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    last, film, until = None, None, 0
    while True:
        ok, frame = cam.read()
        if not ok:
            time.sleep(0.5)
            continue
        now["frame"] = frame
        if film:
            film.write(frame)
            if time.time() > until:
                film.release()
                film = None
        elif now["on"] and last is not None and something_moved(last, frame):
            name = f"motion_{datetime.datetime.now():%Y%m%d_%H%M%S}.mp4"
            film, until = cv2.VideoWriter(os.path.join(FOLDER, name), cv2.VideoWriter_fourcc(*"mp4v"), 20.0, (frame.shape[1], frame.shape[0])), time.time() + RECORD_SECONDS
            threading.Thread(target=tell_jarvis, daemon=True).start()
        last = frame
        time.sleep(0.05)


@app.before_request
def with_token():
    if not hmac.compare_digest(request.headers.get("X-Camera-Token", "").encode(), TOKEN.encode()):
        return jsonify({"error": "X-Camera-Token is missing or wrong"}), 401


@app.get("/video_feed")
def video_feed():
    def frames():
        while True:
            if now["frame"] is not None:
                ok, jpg = cv2.imencode(".jpg", now["frame"])
                if ok:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg.tobytes() + b"\r\n"
            time.sleep(0.1)
    return Response(frames(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.post("/state")
def state():
    now["on"] = bool((request.get_json(silent=True) or {}).get("active"))
    return jsonify({"surveillance_active": now["on"]})


if __name__ == "__main__":
    if not TOKEN:
        sys.exit("JARVIS_CAMERA_TOKEN is not set. Run setup.py on the Jarvis server; both sides need the same one.")
    threading.Thread(target=watch, daemon=True).start()
    app.run(host=BIND, port=PORT)
