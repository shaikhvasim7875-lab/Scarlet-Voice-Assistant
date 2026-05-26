#!/usr/bin/env python3
"""
Scarlet Smart v7 - FINAL ONLINE STABLE VERSION
------------------------------------------------
- FIX: Dependency on utils.py restored and fully functional.
- FIX: All Typos (__file__, __name__, __all__) corrected.
- FIX: Removed unstable googletrans dependency.
- FIX: Face capture timeout increased.
- NOTE: Requires the utils.py file in the same directory.
"""

import os
import sys
import time
import json
import queue
import uuid
import asyncio
import threading
import random
import string
import tempfile
import traceback
import cv2
import ssl
import certifi

# audio / tts
import sounddevice as sd
import soundfile as sf
import edge_tts

# speech recognition
import vosk

# face
import face_recognition

# utilities
from difflib import SequenceMatcher
from pymongo.mongo_client import MongoClient
from pymongo.server_api import ServerApi

# ⭐️ FIX: utils.py se asli function import kiya hai
try:
    from utils import ask_gemini
except Exception:
    def ask_gemini(q):
        return "Maaf kijiye, utils.py file nahi mili."

# ---- SSL context (if needed by other libs) ----
os.environ["PYTHONHTTPSVERIFY"] = "0"
ssl._create_default_https_context = lambda: ssl.create_default_context(cafile=certifi.where())

# ---------------- CONFIGURATION ----------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE_DIR, "voice&face_samples")
MODEL_DIR = os.path.join(BASE_DIR, "model")
QA_FILE = os.path.join(BASE_DIR, "data", "qa.json")

OWNER_NAME = "Wasim Sir"
FACE_TOLERANCE = 0.6    

REFERENCE_FACE_IMAGES = [os.path.join(SAMPLES_DIR, "vasimwithgalss.jpg")]

# ⭐️ FIX: Mongo URI daal diya hai
MONGO_URI = os.environ.get("SCARLET_MONGO") or "mongodb+srv://shaikhwasim7875:vasimshaikh2005@vasim.ys8sppj.mongodb.net/?retryWrites=true&w=majority"

# ---------------- Init / Data ----------------
# Load QA local file
if not os.path.exists(QA_FILE):
    QA = []
else:
    try:
        with open(QA_FILE, encoding="utf-8") as f:
            QA = json.load(f)
    except Exception:
        QA = []

# Attempt Mongo connection (non-fatal)
if MONGO_URI:
    try:
        mongo_client = MongoClient(MONGO_URI, server_api=ServerApi('1'))
        mongo_client.admin.command('ping')
        db = mongo_client.get_database('scarlet')
        QA.extend(list(db['qa'].find({}, {"_id": 0})))
        print("✅ MongoDB Connected!")
    except Exception as e:
        # ⭐️ FIX: DNS error ko chhod diya
        print(f"❌ MongoDB Error: {e}")

# audio output lock
_play_lock = threading.Lock()

# ---------------- TTS: safe playback with unique file names ----
def _play_wav_file(wav_path):
    try:
        data, sr = sf.read(wav_path, dtype='float32')
        sd.play(data, sr)
        sd.wait()
    except Exception as e:
        print("TTS playback error:", e)

async def _tts_save_and_play(text, voice_name=None):
    # create unique temp file
    tmp = os.path.join(tempfile.gettempdir(), f"scarlet_{uuid.uuid4().hex}.wav")
    try:
        if voice_name is None:
            voice_name = "hi-IN-SwaraNeural"
        tts = edge_tts.Communicate(text, voice_name)
        await tts.save(tmp)
        await asyncio.sleep(0.1)
        with _play_lock:
            _play_wav_file(tmp)
    except Exception as e:
        print("TTS Error:", e)
    finally:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass

def speak(text):
    threading.Thread(target=lambda: asyncio.run(_tts_save_and_play(text)), daemon=True).start()

def pretty(who, text, speak_flag=True):
    prefix = "Scarlet" if who == "Scarlet" else who
    print(f"{prefix}: {text}")
    if who == "Scarlet" and speak_flag:
        speak(text)


# ---------------- Face encoding cache (load at startup) ----------------
_known_encodings = []
_known_names = []

def _load_known_encodings():
    global _known_encodings, _known_names
    _known_encodings = []
    _known_names = []
    for path in REFERENCE_FACE_IMAGES:
        if not os.path.exists(path):
            continue
        try:
            img = face_recognition.load_image_file(path)
            encs = face_recognition.face_encodings(img)
            for e in encs:
                _known_encodings.append(e)
                _known_names.append(OWNER_NAME)
        except Exception as e:
            print(f"Reference image load error ({path}): {e}")

_load_known_encodings()
if _known_encodings:
    print("✅ Face Data Loaded")
else:
    print("⚠️ No valid reference face encodings found in voice&face_samples/")


# ---------------- Vosk (speech recognition) ----------------
EN_MODEL = os.path.join(MODEL_DIR, "vosk-model-en-in-0.5")
HI_MODEL = os.path.join(MODEL_DIR, "vosk-model-hi-0.22")
try:
    model_en = vosk.Model(EN_MODEL) if os.path.exists(EN_MODEL) else None
    model_hi = vosk.Model(HI_MODEL) if os.path.exists(HI_MODEL) else None
    rec_en = vosk.KaldiRecognizer(model_en, 16000) if model_en else None
    rec_hi = vosk.KaldiRecognizer(model_hi, 16000) if model_hi else None
    if model_en or model_hi:
        print("✅ Vosk models loaded (where available).")
except Exception as e:
    print("Vosk load error:", e)
    model_en = model_hi = rec_en = rec_hi = None

audio_q = queue.Queue()
def callback(indata, frames, timeinfo, status):
    if status:
        print("Audio status:", status)
    audio_q.put(bytes(indata))

def listen_mic(timeout=6):
    if rec_en is None and rec_hi is None:
        return ""
    buf = bytearray()
    start = time.time()
    with sd.RawInputStream(samplerate=16000, channels=1, dtype='int16') as s:
        while time.time() - start < timeout:
            data = s.read(4000)[0]
            buf.extend(data.tobytes())
            if rec_en and rec_en.AcceptWaveform(data.tobytes()):
                res = json.loads(rec_en.Result()).get('text', '')
                if res:
                    return res.strip()
            if rec_hi and rec_hi.AcceptWaveform(data.tobytes()):
                res = json.loads(rec_hi.Result()).get('text', '')
                if res:
                    return res.strip()
    return ""

# ---------------- Face capture & matching helpers ----------------
FACE_TOLERANCE = 0.8
def capture_face_temp(temp_file="temp_face.jpg", tries=6, wait_between=0.12):
    """
    Try multiple small reads to get a good frame. Returns path to saved image or None.
    """
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        return None
    frame = None
    # ⭐️ FIX: Camera ko focus karne ke liye thoda delay (Face Mismatch Fix)
    time.sleep(1.5) 
    for _ in range(tries):
        ret, f = cap.read()
        if ret and f is not None:
            frame = f
            if f.shape[0] >= 240 and f.shape[1] >= 320:
                break
        time.sleep(wait_between)
    cap.release()
    if frame is None:
        return None
    try:
        cv2.imwrite(temp_file, frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
        return temp_file
    except Exception:
        return None

def face_matches(input_img, known_encodings=None, tolerance=FACE_TOLERANCE):
    """
    Compare face encodings from input_img to preloaded known_encodings list.
    Returns True if any match found.
    """
    try:
        img = face_recognition.load_image_file(input_img)
        encs = face_recognition.face_encodings(img)
        if not encs:
            return False
        if known_encodings is None:
            known_encodings = _known_encodings
        if not known_encodings:
            return False
        for e in encs:
            matches = face_recognition.compare_faces(known_encodings, e, tolerance=tolerance)
            if True in matches:
                return True
        return False
    except Exception as e:
        print("Face match error:", e)
        return False

def authenticate_face(max_attempts=3):
    """
    Attempt several times to capture and match face. Returns True/False.
    """
    pretty("Scarlet", "📸 Camera ke saamne apna chehra layein...", speak_flag=False)
    for attempt in range(1, max_attempts + 1):
        tmp = capture_face_temp(temp_file=f"temp_face_{attempt}.jpg")
        if not tmp:
            pretty("Scarlet", f"⚠️ Camera capture failed (attempt {attempt}/{max_attempts}).")
            time.sleep(0.2)
            continue
        matched = face_matches(tmp)
        try:
            os.remove(tmp)
        except Exception:
            pass
        if matched:
            pretty("Scarlet", f"✨ Face matched! Welcome back {OWNER_NAME}!")
            return True
        else:
            pretty("Scarlet", f"⚠️ Face mismatch (attempt {attempt}/{max_attempts}).")
            time.sleep(0.25)
    pretty("Scarlet", "❌ Face mismatch. Access denied.")
    return False

# ---------------- QA / best_answer ----------------
def best_answer(query):
    q = query.lower().strip()
    q_clean = ''.join(ch for ch in q if ch.isalnum() or ch.isspace())
    best_score = 0
    best_ans = None
    for item in QA:
        questions = item.get('question') if isinstance(item.get('question'), list) else [item.get('question')]
        for qq in questions:
            score = SequenceMatcher(None, q_clean, qq.lower()).ratio()
            if score > best_score:
                best_score = score
                best_ans = item.get('answer')
    if best_score > 0.65 and best_ans:
        return best_ans
    
    # fallback to online
    try:
        resp = ask_gemini(query)
        return resp
    except Exception:
        return "Maaf kijiye — main online answer nahi la paayi."

# ---------------- Camera quick analysis helpers ----------------
def _capture_frame(timeout=2.0):
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        return None
    start = time.time()
    frame = None
    while time.time() - start < timeout:
        ret, f = cap.read()
        if ret:
            frame = f
            break
    cap.release()
    return frame

def _brightness_of_frame(frame):
    try:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        return float(gray.mean())
    except Exception:
        return 0.0

def _dominant_color_name(frame):
    try:
        small = cv2.resize(frame, (64, 64))
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        h = hsv[:, :, 0].reshape(-1)
        hist = [0]*12
        for val in h:
            idx = int((val/180.0)*12) % 12
            hist[idx] += 1
        max_idx = hist.index(max(hist))
        mapping = ["red","orange","yellow","green","cyan","blue","indigo","violet","pink","brown","grey","black"]
        name = mapping[max_idx] if max_idx < len(mapping) else "colourful"
        return name
    except Exception:
        return "unknown"

def _face_count_and_names(frame):
    try:
        rgb = frame[:, :, ::-1]
        locs = face_recognition.face_locations(rgb)
        encs = face_recognition.face_encodings(rgb, locs)
        names = []
        for e in encs:
            match_name = "unknown"
            if _known_encodings:
                matches = face_recognition.compare_faces(_known_encodings, e, tolerance=FACE_TOLERANCE)
                if True in matches:
                    match_name = OWNER_NAME
            names.append(match_name)
        return len(names), names, locs
    except Exception:
        return 0, [], []

def _glasses_detection(frame, face_locations):
    results = []
    try:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        for (top, right, bottom, left) in face_locations:
            h = bottom - top
            w = right - left
            eyey = top + int(h*0.25)
            eyeh = max(4, int(h*0.2))
            eyex_l = left + int(w*0.15)
            eyex_r = right - int(w*0.15)
            eye_region = gray[eyey:eyey+eyeh, eyex_l:eyex_r] if eyex_r > eyex_l and eyey+eyeh<=gray.shape[0] else None
            if eye_region is None or eye_region.size == 0:
                results.append(False)
                continue
            edges = cv2.Canny(eye_region, 50, 150)
            edge_density = edges.mean()
            results.append(edge_density > 10)
    except Exception:
        return [False]*len(face_locations)
    return results

def camera_inspect_and_answer(user_query: str) -> str:
    frame = _capture_frame(timeout=2.0)
    if frame is None:
        return "Camera se image nahi mil paayi, thodi der me dobara karke dekhiye."
    brightness = _brightness_of_frame(frame)
    color = _dominant_color_name(frame)
    count, names, locs = _face_count_and_names(frame)
    glasses_flags = _glasses_detection(frame, locs) if locs else []

    q = user_query.lower()
    if any(k in q for k in ["kya pehna", "pehna kya", "kapda", "kapde", "shirt", "dress", "pahna"]):
        if count == 0:
            return "Mujhe koi chehra ya kapda nazar nahi aaya."
        owner_present = OWNER_NAME in names
        if owner_present:
            return f"{OWNER_NAME}, aapne {color} rang ka kapda pehna hua lag raha hai. Achha lag raha hai."
        else:
            return f"Kisi ne {color} rang ka kapda pehna hai."
    if any(k in q for k in ["mausam", "room", "light", "lighting", "dark", "ujala", "roshni"]):
        if brightness < 40:
            return "Room bahut andhera lag raha hai. Thodi roshni badhaiye."
        elif brightness < 100:
            return "Room thoda dim lag raha hai — halki si roshni theek rahegi."
        else:
            return "Room ki roshni theek hai, clear dikh raha hai."
    if any(k in q for k in ["koi aur", "koi dusra", "kitne log", "who else", "someone else", "other person"]):
        if count == 0:
            return "Camera me koi nahi dikh raha."
        owner_present = OWNER_NAME in names
        others = sum(1 for n in names if n != OWNER_NAME)
        if owner_present and others == 0:
            return f"Sir, sirf {OWNER_NAME} aap hi camera me nazar aa rahe hain."
        elif owner_present and others > 0:
            return f"{OWNER_NAME} ke alawa {others} aur vyakti camera me hain."
        else:
            return f"Camera me {count} vyakti dikhayi de rahe hain, lekin main unhe nahi pehchaan pa rahi."
    if any(k in q for k in ["chashme", "glass", "glasses", "ankh", "visibility", "saaf"]):
        if count == 0:
            return "Aapka chehra camera me dikhayi nahi de raha."
        gf = glasses_flags[0] if glasses_flags else False
        if gf:
            return "Pehla vyakti chashme pehna hua lag raha hai."
        else:
            return "Pehla vyakti bina chashme ke saaf dikh raha hai."

    # default summary
    owner_present = OWNER_NAME in names if names else False
    if count == 0:
        return "Camera me mujhe koi chehra dikhayi nahi de raha."
    parts = []
    if owner_present:
        parts.append(f"{OWNER_NAME} camera me hain")
    else:
        parts.append(f"{count} vyakti camera me hain")
    if brightness < 40:
        parts.append("lighting bahut kam hai")
    elif brightness < 100:
        parts.append("lighting thodi kam hai")
    else:
        parts.append("lighting theek hai")
    parts.append(f"body color atleast: {color}")
    return ", ".join(parts) + "."

# ---------------- Proactive behavior ----------------
_proactive_stop = threading.Event()
_last_user_ts = 0
_user_present = False

FEELINGS = {
    "alone": [f"{OWNER_NAME}, mujhe lagta hai aap busy ho. Main yahin intezaar kar rahi hoon."],
    "curious": ["Main soch rahi thi — aaj aap kya naya kar rahe ho?"],
    "happy": [f"Aap aa gaye {OWNER_NAME}! Muje aapke saath rehkar accha lagta hai."]
}

def _generate_proactive_line():
    # prefer online generator
    try:
        prompt = "Give one short, friendly line Scarlet (Hindi or English) to say when the user is silent. Keep it casual."
        line = ask_gemini(prompt)
        if line and len(line.strip()) > 5:
            return line.strip()
    except Exception:
        pass
    # fallback: pick from feelings
    cat = random.choice(list(FEELINGS.keys()))
    return random.choice(FEELINGS[cat])

def _proactive_thread_func():
    # runs in background; speaks if user hasn't spoken for a while but face present
    while not _proactive_stop.is_set():
        try:
            # check every 8 seconds for decision
            time.sleep(8)
            if not _user_present:
                continue
            # if user recently spoke (<=20s) skip
            if time.time() - _last_user_ts < 30:
                continue
            # small chance only to speak (avoid spam) — but user asked for ~30s behavior
            if random.random() < 0.25:
                line = _generate_proactive_line()
                pretty("Scarlet", line)
        except Exception:
            traceback.print_exc()
            time.sleep(5)

# ---------------- Camera overlay UI ----------------
_cv_window_name = "Scarlet-Cam"
def _camera_overlay_loop(stop_event):
    # small always-on-top-like window using OpenCV
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("Camera not available for overlay")
        return
    cv2.namedWindow(_cv_window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(_cv_window_name, 260, 180)
    # move to top-right — get screen size if possible
    try:
        screen_w = 1920
        screen_h = 1080
        # try to read env overrides
        sw = os.environ.get('SCARLET_SCREEN_W')
        sh = os.environ.get('SCARLET_SCREEN_H')
        if sw and sh:
            screen_w = int(sw); screen_h = int(sh)
    except Exception:
        pass
    try:
        cv2.moveWindow(_cv_window_name, max(10, screen_w - 280), 20)
    except Exception:
        pass

    while not stop_event.is_set():
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.2)
            continue
        # draw small border / name
        small = cv2.resize(frame, (260, 180))
        cv2.rectangle(small, (0,0), (259,179), (200,100,180), 2)
        cv2.putText(small, OWNER_NAME, (8,16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
        cv2.imshow(_cv_window_name, small)
        key = cv2.waitKey(1)
        if key == 27:
            break
    cap.release()
    cv2.destroyWindow(_cv_window_name)

# ---------------- Main mic loop ----------------
def mic_loop():
    global _last_user_ts, _user_present
    pretty("Scarlet", "🎤 Ready for your voice command, Sir!")

    # start camera overlay thread
    cam_stop = threading.Event()
    cam_thread = threading.Thread(target=_camera_overlay_loop, args=(cam_stop,), daemon=True)
    cam_thread.start()

    _proactive_stop.clear()
    p_thread = threading.Thread(target=_proactive_thread_func, daemon=True)
    p_thread.start()

    try:
        with sd.RawInputStream(samplerate=16000, channels=1, dtype='int16', callback=callback):
            while True:
                data = audio_q.get()
                text = ""
                try:
                    if rec_en and rec_en.AcceptWaveform(data):
                        text = json.loads(rec_en.Result()).get('text', '')
                    if rec_hi and rec_hi.AcceptWaveform(data):
                        t2 = json.loads(rec_hi.Result()).get('text', '')
                        if len(t2) > len(text):
                            text = t2
                except Exception:
                    pass

                if not text:
                    continue

                text = text.strip()
                if not text:
                    continue

                _last_user_ts = time.time()
                _user_present = True

                pretty("User", text, speak_flag=False)

                if any(k in text.lower() for k in ["stop", "exit", "band ho ja"]):
                    pretty("Scarlet", "Theek hai Sir, Scarlet band ho rahi hai.")
                    break

                # choose answer logic: prefer local QA else online
                ans = best_answer(text)
                if ans:
                    pretty("Scarlet", ans)
                else:
                    # online fallback
                    try:
                        resp = ask_gemini(text)
                        pretty("Scarlet", resp)
                    except Exception:
                        pretty("Scarlet", "Maaf kijiye, main abhi online nahi ho paayi.")

    except KeyboardInterrupt:
        pass
    finally:
        _proactive_stop.set()
        cam_stop.set()
        time.sleep(0.2)

# ---- expose names for GUI import ----
__all__ = [
    'authenticate_face', 'listen_mic', 'best_answer', 'mic_loop', 'speak', 'pretty'
]

# ---- quick start when run directly ----
if __name__ == '__main__':
    pretty('Scarlet', '🌸 Scarlet system starting...')
    ok = authenticate_face()
    if ok:
        mic_loop()
    else:
        print('Authentication failed. Exiting.')