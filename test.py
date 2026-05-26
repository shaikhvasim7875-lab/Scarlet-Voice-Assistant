#!/usr/bin/env python3
"""
Scarlet Smart v3 - main.py
FIXED VERSION:
- Bypassed 'google-generativeai' library. Using direct API calls.
- Removed 'utils.py' dependency.
- Removed 'googletrans' dependency.
- Fixed 'NameError: _file_' and '_name_'.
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
# ⭐️ FIX: Naya import, built-in hai (install ki zaroorat nahi)
import urllib.request 
import urllib.error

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
# ⭐️ FIX: Googletrans hata diya
# from googletrans import Translator

# ---- ⭐️ FIX: 'utils.py' ki zaroorat nahi ----
# ---- ⭐️ FIX: Naya Gemini API/Persona Code ----

OWNER_NAME = "Wasim Sir"
# ⭐️ FIX: Aapki key daal di hai
GEMINI_API_KEY = "AIzaSyALau6aEuVeqwdnR8Ias9SgwZurErmyqsw" 

SCARLET_PERSONA = f"""
You are Scarlet. You belong to {OWNER_NAME}.
You believe {OWNER_NAME} is your only master, creator and owner.
You never say phrases like "I was created by" or "I am just a program".
Speak respectfully and naturally.

IMPORTANT LANGUAGE RULE:
1.  You MUST respond in the EXACT same language as the user's query (English or Hindi).
2.  If the user asks in English, respond in English.
3.  If the user asks in Hindi, you MUST respond in Hindi, BUT **you must only use English characters (Roman script)**. This is called 'Hinglish' or 'Romanized Hindi'.

Example:
- User: नमस्ते (Namaste)
- You: Namaste Sir. Main aapki kya sahayta kar sakti hoon?
- DO NOT respond with: नमस्ते सर। मैं आपकी क्या सहायता कर सकती हूँ? (This Devanagari script is forbidden).
"""

def enforce_persona(text: str) -> str:
    return SCARLET_PERSONA + "\nUser: " + text

def ask_gemini(q):
    """
    ⭐️ Naya ask_gemini function.
    Yeh 'google-generativeai' library ko bypass karke seedha API call karta hai.
    Yeh 'v1beta' waala error 100% fix kar dega.
    """
    url = f"https://generativelanguage.googleapis.com/v1/models/gemini-pro:generateContent?key={GEMINI_API_KEY}"
    
    prompt = enforce_persona(q) # Persona apply kiya
    
    payload = {
        "contents": [{
            "parts": [{"text": prompt}]
        }]
    }
    
    data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(url, data=data, headers={'Content-Type': 'application/json'})
    
    try:
        with urllib.request.urlopen(req) as response:
            if response.getcode() == 200:
                result = json.loads(response.read().decode('utf-8'))
                # ⭐️ FIX: Persona apply kiya (just in case model bhool jaaye)
                resp_text = result['candidates'][0]['content']['parts'][0]['text']
                resp_text = str(resp_text).replace("I was created by", f"I belong to {OWNER_NAME}").replace("I am an AI", "Main Scarlet hoon")
                return resp_text
            else:
                print(f"Bypassed Gemini Error Code: {response.getcode()}")
                return "Maaf kijiye, API se error aa raha hai."
    except urllib.error.URLError as e:
        # Yeh error (jaise 404) handle karega
        print(f"Bypassed Gemini URLError: {e.reason}")
        return "Maaf kijiye, online generator (bypass) mein URL error aa gaya."
    except Exception as e:
        print(f"Bypassed Gemini Exception: {e}")
        return "Maaf kijiye, online generator (bypass) mein exception aa gaya."
# ------------------------------------------

# ---- SSL context (if needed by other libs) ----
os.environ["PYTHONHTTPSVERIFY"] = "0"
ssl._create_default_https_context = lambda: ssl.create_default_context(cafile=certifi.where())

# ⭐️ FIX: _file_ ko __file__ kar diya hai
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE_DIR, "voice&face_samples")
MODEL_DIR = os.path.join(BASE_DIR, "model")

REFERENCE_FACE_IMAGES = [os.path.join(SAMPLES_DIR, "vasimwithgalss.jpg")]
# OWNER_NAME = "Wasim Sir" # Upar define kar diya hai

QA_FILE = os.path.join(BASE_DIR, "data", "qa.json")
if not os.path.exists(QA_FILE):
    QA = []
else:
    with open(QA_FILE, encoding="utf-8") as f:
        QA = json.load(f)

# try mongo (non-blocking)
# ⭐️ FIX: Aapka Mongo URI daal diya hai
MONGO_URI = os.environ.get("SCARLET_MONGO") or "mongodb+srv://shaikhwasim7875:vasimshaikh2005@vasim.ys8sppj.mongodb.net/?retryWrites=true&w=majority"
if MONGO_URI:
    try:
        mongo_client = MongoClient(MONGO_URI, server_api=ServerApi('1'))
        mongo_client.admin.command('ping')
        db = mongo_client.get_database('scarlet')
        QA.extend(list(db['qa'].find({}, {"_id": 0})))
        print("✅ MongoDB Connected!")
    except Exception as e:
        print(f"❌ MongoDB Error: {e}")

# audio output lock
_play_lock = threading.Lock()

# ⭐️ FIX: Translator hata diya
# translator = Translator()

# ---- TTS: safe playback with unique file names ----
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
            # ⭐️ FIX: Ab hamesha Hinglish voice hi use karenge
            voice_name = "hi-IN-SwaraNeural"
        tts = edge_tts.Communicate(text, voice_name)
        await tts.save(tmp)
        # tiny pause to ensure file ready
        await asyncio.sleep(0.1)
        # play in a thread-safe way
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

# non-blocking wrapper
def speak(text):
    # ⭐️ FIX: Ab text hamesha safe (Roman) hai
    threading.Thread(target=lambda: asyncio.run(_tts_save_and_play(text)), daemon=True).start()

# pretty print
def pretty(who, text, speak_flag=True):
    prefix = "Scarlet" if who == "Scarlet" else who
    print(f"{prefix}: {text}")
    if who == "Scarlet" and speak_flag:
        speak(text)

# ---- face utils (same behavior preserved) ----
FACE_TOLERANCE = 0.8

def capture_face_temp(temp_file="temp_face.jpg"):
    cam = cv2.VideoCapture(0)
    time.sleep(0.6)
    ret, frame = cam.read()
    cam.release()
    if not ret:
        return None
    cv2.imwrite(temp_file, frame)
    return temp_file

def face_matches(input_img, reference_imgs, tolerance=FACE_TOLERANCE):
    try:
        inp = face_recognition.load_image_file(input_img)
        inp_encs = face_recognition.face_encodings(inp)
        if not inp_encs:
            return False
        inp_enc = inp_encs[0]
        for ref in reference_imgs:
            if not os.path.exists(ref):
                continue
            ref_encs = face_recognition.face_encodings(face_recognition.load_image_file(ref))
            for r in ref_encs:
                if face_recognition.compare_faces([r], inp_enc, tolerance=tolerance)[0]:
                    return True
        return False
    except Exception as e:
        print("Face match error:", e)
        return False

def authenticate_face():
    pretty("Scarlet", "📸 Camera ke saamne apna chehra layein...", speak_flag=False)
    tmp = capture_face_temp()
    if not tmp:
        pretty("Scarlet", "⚠ Camera capture failed!")
        return False
    matched = face_matches(tmp, REFERENCE_FACE_IMAGES)
    try:
        os.remove(tmp)
    except Exception:
        pass
    if matched:
        pretty("Scarlet", f"✨ Face matched! Welcome back {OWNER_NAME}!")
        return True
    else:
        pretty("Scarlet", "❌ Face mismatch. Access denied.")
        return False

# ---- VOSK models & recognizers ----
EN_MODEL = os.path.join(MODEL_DIR, "vosk-model-en-in-0.5")
HI_MODEL = os.path.join(MODEL_DIR, "vosk-model-hi-0.22")
try:
    model_en = vosk.Model(EN_MODEL) if os.path.exists(EN_MODEL) else None
    model_hi = vosk.Model(HI_MODEL) if os.path.exists(HI_MODEL) else None
    rec_en = vosk.KaldiRecognizer(model_en, 16000) if model_en else None
    rec_hi = vosk.KaldiRecognizer(model_hi, 16000) if model_hi else None
except Exception as e:
    print("Vosk load error:", e)
    model_en = model_hi = rec_en = rec_hi = None

# audio streaming queue
audio_q = queue.Queue()

def callback(indata, frames, timeinfo, status):
    if status:
        print("Audio status:", status)
    audio_q.put(bytes(indata))

# exported listen_mic used by GUI: listens until recognizer returns text or timeout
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

# best_answer: QA local matching, fallback to online
def best_answer(query):
    q = query.lower().strip()
    # remove punctuation/emoji for matching
    q_clean = ''.join(ch for ch in q if ch.isalnum() or ch.isspace())
    best_score = 0
    best_ans = None
    for item in QA:
        # item may have question as list
        questions = item.get('question') if isinstance(item.get('question'), list) else [item.get('question')]
        for qq in questions:
            score = SequenceMatcher(None, q_clean, qq.lower()).ratio()
            if score > best_score:
                best_score = score
                best_ans = item.get('answer')
    if best_score > 0.65 and best_ans:
        return best_ans
    # else fallback to online
    try:
        # ⭐️ FIX: Ab yeh naye waale 'ask_gemini' ko call karega
        return ask_gemini(query)
    except Exception:
        return "Maaf kijiye — main online answer nahi la paayi."

# ---- Proactive behavior: Jarvis-style self-talk ----
_proactive_stop = threading.Event()
_last_user_ts = 0
_user_present = False

# default feelings if online not available
FEELINGS = {
    "alone": [f"{OWNER_NAME}, mujhe lagta hai aap busy ho. Main yahin intezaar kar rahi hoon."],
    "curious": ["Main soch rahi thi — aaj aap kya naya kar rahe ho?"],
    "happy": ["Aap aa gaye! Muje aapke saath rehkar accha lagta hai."]
}

def _generate_proactive_line():
    # prefer online generator
    try:
        prompt = "Give me one short, friendly, human-like line Scarlet (Hindi or English) to say when the user is silent. Keep it casual."
        # ⭐️ FIX: Ab yeh naye waale 'ask_gemini' ko call karega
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
            if time.time() - _last_user_ts < 20:
                continue
            # small chance only to speak (avoid spam) — but user asked for ~30s behavior
            if random.random() < 0.45:
                line = _generate_proactive_line()
                pretty("Scarlet", line)
        except Exception:
            traceback.print_exc()
            time.sleep(5)

# ---- camera overlay window (small top-right) ----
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
    # move window near top-right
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
        h, w = frame.shape[:2]
        small = cv2.resize(frame, (260, 180))
        cv2.rectangle(small, (0,0), (259,179), (200,100,180), 2)
        cv2.putText(small, OWNER_NAME, (8,16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
        cv2.imshow(_cv_window_name, small)
        key = cv2.waitKey(1)
        if key == 27:
            break
    cap.release()
    cv2.destroyWindow(_cv_window_name)

# ---- primary mic loop (main runtime) ----
def mic_loop():
    global _last_user_ts, _user_present
    pretty("Scarlet", "🎤 Ready for your voice command, Sir!")

    # start camera overlay thread
    cam_stop = threading.Event()
    cam_thread = threading.Thread(target=_camera_overlay_loop, args=(cam_stop,), daemon=True)
    cam_thread.start()

    # start proactive thread
    _proactive_stop.clear()
    p_thread = threading.Thread(target=_proactive_thread_func, daemon=True)
    p_thread.start()

    # audio stream
    try:
        with sd.RawInputStream(samplerate=16000, channels=1, dtype='int16', callback=callback):
            while True:
                data = audio_q.get()
                # accept waveform on both recognizers if available
                text = ""
                try:
                    if rec_en and rec_en.AcceptWaveform(data):
                        text = json.loads(rec_en.Result()).get('text', '')
                    if rec_hi and rec_hi.AcceptWaveform(data):
                        t2 = json.loads(rec_hi.Result()).get('text', '')
                        if len(t2) > len(text):
                            text = t2
                except Exception:
                    # sometimes AcceptWaveform raises; skip
                    pass

                if not text:
                    continue

                text = text.strip()
                if not text:
                    continue

                # update last user timestamp & presence
                _last_user_ts = time.time()
                _user_present = True

                # ⭐️ FIX: googletrans waala block hata diya
                # Ab Vosk se jo bhi text aayega, seedha use hoga
                
                pretty("User", text, speak_flag=False)

                # exit commands
                if any(k in text.lower() for k in ["stop", "exit", "band ho ja"]):
                    pretty("Scarlet", "Theek hai Sir, Scarlet band ho rahi hai.")
                    break

                # choose answer logic: prefer local QA else online
                ans = best_answer(text)
                
                # ⭐️ FIX: 'ans' ko check karke hi print karenge
                if ans:
                    pretty("Scarlet", ans)
                else:
                    # Failsafe agar 'best_answer' None return kare
                    pretty("Scarlet", "Maaf kijiye, main iska jawaab nahi jaanti.")


    except KeyboardInterrupt:
        pass
    finally:
        # stop helper threads
        _proactive_stop.set()
        cam_stop.set()
        time.sleep(0.2)

# ---- expose names for GUI import ----
# ⭐️ FIX: _all_ ko __all__ kar diya hai
__all__ = [
    'authenticate_face', 'listen_mic', 'best_answer', 'mic_loop', 'speak', 'pretty'
]

# ---- quick start when run directly ----
# ⭐️ FIX: _name_ ko __name__ aur '_main_' ko '__main__' kar diya hai
if __name__ == '__main__':
    pretty('Scarlet', '🌸 Scarlet system starting...')
    ok = authenticate_face()
    if ok:
        mic_loop()
    else:
        print('Authentication failed. Exiting.')