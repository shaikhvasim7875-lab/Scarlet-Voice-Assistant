#!/usr/bin/env python3
"""
Scarlet AI Assistant - Single File GUI Version (Version F)
------------------------------------------------
- All code (Logic + GUI) in one file.
- Attractive GUI using CustomTkinter.
- Start/Stop/Exit buttons.
- Bilingual (Hindi/English) and Roman-Script (Hinglish) output.
- Hybrid Vision (Gemini + Local).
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
import math

# --- GUI Imports ---
import customtkinter as ctk

# --- NAYE IMPORTS ----
import io
import google.generativeai as genai
from PIL import Image

# --- audio / tts ---
import sounddevice as sd
import soundfile as sf
import edge_tts

# --- speech recognition ---
import vosk

# --- face ---
import face_recognition

# --- utilities ---
from difflib import SequenceMatcher
from pymongo.mongo_client import MongoClient
from pymongo.server_api import ServerApi
from googletrans import Translator

# try user utils for online answers
try:
    from utils import ask_gemini
except Exception:
    def ask_gemini(q):
        return "I'm here — online generator not available."

# ---- Persona / Owner Memory ----
OWNER_NAME = "Wasim Sir"
# ---- ⭐️ ROMAN SCRIPT FIX: Persona ko Hinglish mein type karne ko kaha hai ----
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

# ---- NAYA: Gemini Vision Config ----
try:
    # ⬇️⬇️⬇️ AAPKI KEY YAHAN HAI (BINA !!!! KE) ⬇️⬇️⬇️
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or "AIzaSyDQ1bQ8JFIKNo5xxbc1zbvF25YRku8UUIA"
    
    # ---- API KEY FIX: 'if' condition theek kar di hai ----
    if not GEMINI_API_KEY or GEMINI_API_KEY == "!!!!_AAPKI_KEY_YAHAN_PASTE_KAREIN_!!!!":
        print("⚠️ Gemini API Key nahi mili. Visual queries kaam nahi karengi.")
        vision_model = None
    else:
        genai.configure(api_key=GEMINI_API_KEY)
        # ---- ⭐️ MODEL FIX: 'gemini-pro-vision' use karein ----
        vision_model = genai.GenerativeModel('gemini-pro-vision') 
        print("✅ Gemini Vision Model Loaded!")
except Exception as e:
    print(f"❌ Gemini Vision Error: {e}")
    vision_model = None
# -----------------------------------


# ---- SSL context ----
os.environ["PYTHONHTTPSVERIFY"] = "0"
ssl._create_default_https_context = lambda: ssl.create_default_context(cafile=certifi.where())

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE_DIR, "voice&face_samples")
MODEL_DIR = os.path.join(BASE_DIR, "model")

REFERENCE_FACE_IMAGES = [os.path.join(SAMPLES_DIR, "vasimwithgalss.jpg")]
QA_FILE = os.path.join(BASE_DIR, "data", "qa.json")
if not os.path.exists(QA_FILE):
    QA = []
else:
    with open(QA_FILE, encoding="utf-8") as f:
        QA = json.load(f)

# try mongo (optional)
MONGO_URI = os.environ.get("SCARLET_MONGO") or ""
if MONGO_URI:
    try:
        mongo_client = MongoClient(MONGO_URI, server_api=ServerApi('1'))
        mongo_client.admin.command('ping')
        db = mongo_client.get_database('scarlet')
        QA.extend(list(db['qa'].find({}, {"_id": 0})))
        print("✅ MongoDB Connected!")
    except Exception as e:
        print("❌ MongoDB Error:", e)

# audio output lock
_play_lock = threading.Lock()

translator = Translator()

# ---- TTS helper ----
def _play_wav_file(wav_path):
    try:
        data, sr = sf.read(wav_path, dtype='float32')
        sd.play(data, sr)
        sd.wait()
    except Exception as e:
        print("TTS playback error:", e)

async def _tts_save_and_play(text, voice_name=None):
    tmp = os.path.join(tempfile.gettempdir(), f"scarlet_{uuid.uuid4().hex}.wav")
    try:
        if voice_name is None:
            voice_name = "hi-IN-SwaraNeural" if any('\u0900' <= ch <= '\u097F' for ch in text) else "en-IN-NeerjaNeural"
        tts = edge_tts.Communicate(text, voice_name)
        await tts.save(tmp)
        await asyncio.sleep(0.08)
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
    safe_text = ''.join(ch for ch in text if ch in string.printable or '\u0900' <= ch <= '\u097F')
    threading.Thread(target=lambda: asyncio.run(_tts_save_and_play(safe_text)), daemon=True).start()

# ---- ⭐️ ROMAN SCRIPT FIX: pretty() function ko update kiya hai ----
# pretty print
def pretty(who, text, speak_flag=True):
    prefix = "Scarlet" if who == "Scarlet" else who
    
    text_to_print = str(text) # Make sure it's a string

    try:
        # Check if the text has Hindi (Devanagari) characters
        if any('\u0900' <= ch <= '\u097F' for ch in text_to_print):
            # If yes, get the pronunciation (Roman script)
            # We use dest='hi' to get Hindi pronunciation
            trans_result = translator.translate(text_to_print, src='hi', dest='hi')
            
            # The pronunciation field is what we want
            if trans_result.pronunciation:
                text_to_print = trans_result.pronunciation
            else:
                # Failsafe: if pronunciation is missing, just use the text (might be Roman already)
                text_to_print = trans_result.text
    except Exception as e:
        # If translation fails, just use the original text
        text_to_print = str(text)
        # print(f"[Transliteration Error: {e}]") # Optional: for debugging
    
    print(f"{prefix}: {text_to_print}") # Print the Romanized text
    
    if who == "Scarlet" and speak_flag:
        speak(text) # Speak the ORIGINAL text (so voice is correct Hindi)
# -----------------------------------------------------------------

# ---- Face utils ----
FACE_TOLERANCE = 0.8

def capture_face_temp(temp_file="temp_face.jpg", timeout=2.0):
    cap = cv2.VideoCapture(0)
    start = time.time()
    got = False
    frame = None
    while time.time() - start < timeout:
        ret, f = cap.read()
        if ret:
            frame = f
            got = True
            break
    cap.release()
    if not got or frame is None:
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
        pretty("Scarlet", "⚠️ Camera capture failed!")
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

# best_answer: local QA matching then online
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
    try:
        persona_q = enforce_persona(query)
        resp = ask_gemini(persona_q)
        if isinstance(resp, dict):
            resp = resp.get('text', str(resp))
        resp = str(resp).replace("I was created by", f"I belong to {OWNER_NAME}").replace("I am an AI", "Main Scarlet hoon")
        return resp
    except Exception:
        return "Maaf kijiye — main online answer nahi la paayi."


# ---- NAYA: Gemini Vision Function ----
def answer_visual_question(frame, text_query):
    """
    Naya function: Frame aur Sawaal ko Gemini Vision ko bhejta hai.
    """
    if vision_model is None:
        return "Gemini Vision model load nahi hua. API Key check karein."
    
    try:
        # Convert OpenCV BGR frame to RGB
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        # Convert to PIL Image
        pil_image = Image.fromarray(rgb_frame)
        
        # Prepare prompt
        prompt_parts = [
            enforce_persona(text_query), # Apply persona
            pil_image
        ]
        
        # Generate content
        response = vision_model.generate_content(prompt_parts)
        
        # Purana persona enforcement (just in case)
        resp_text = str(response.text).replace("I was created by", f"I belong to {OWNER_NAME}").replace("I am an AI", "Main Scarlet hoon")
        return resp_text

    except Exception as e:
        print(f"Vision query error: {e}")
        return "Maaf kijiye, main camera se dekh kar samajh nahi paayi."
# -------------------------------------


# ---- Camera analysis helpers for on-demand queries (Version B) ----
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
        known_encodings = []
        for ref in REFERENCE_FACE_IMAGES:
            if os.path.exists(ref):
                try:
                    reff = face_recognition.load_image_file(ref)
                    re_encs = face_recognition.face_encodings(reff)
                    known_encodings.extend(re_encs)
                except Exception:
                    pass
        for e in encs:
            match_name = "unknown"
            if known_encodings:
                matches = face_recognition.compare_faces(known_encodings, e, tolerance=FACE_TOLERANCE)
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
    
    if any(k in q for k in ["mausam", "room", "light", "lighting", "dark", "ujala", "roshni"]):
        if brightness < 40:
            return "Room bahut andhera lag raha hai. Thodi roshni badhaiye."
        elif brightness < 100:
            return "Room thoda dim lag raha hai — halki si roshni theek rahegi."
        else:
            return "Room ki roshni theek hai, clear dikh raha hai."
    
    if any(k in q for k in ["koi aur", "koi dusra", "kitne log", "who else", "kisne", "someone else", "other person"]):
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
    
    if any(k in q for k in ["chashme", "glass", "glasses", "ankh", "face clear", "visibility", "saaf"]):
        if count == 0:
            return "Aapka chehra camera me dikhayi nahi de raha."
        gf = glasses_flags[0] if glasses_flags else False
        if gf:
            return "Pehla vyakti chashme pehna hua lag raha hai."
        else:
            return "Pehla vyakti bina chashme ke saaf dikh raha hai."
    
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

# ---- Proactive behavior ----
_proactive_stop = threading.Event()
_last_user_ts = 0
_user_present = False

FEELINGS = {
    "alone": [f"{OWNER_NAME}, mujhe lagta hai aap busy ho. Main yahin intezaar kar rahi hoon."],
    "curious": ["Main soch rahi thi — aaj aap kya naya kar rahe ho?"],
    "happy": [f"Aap aa gaye {OWNER_NAME}! Muje aapke saath rehkar accha lagta hai."]
}

def _generate_proactive_line():
    try:
        prompt = "Give one short, friendly line Scarlet (Hindi/English) to say when the user is silent. Keep it casual."
        line = ask_gemini(enforce_persona(prompt))
        if line and len(str(line).strip()) > 5:
            return str(line).strip()
    except Exception:
        pass
    cat = random.choice(list(FEELINGS.keys()))
    return random.choice(FEELINGS[cat])

def _proactive_thread_func():
    while not _proactive_stop.is_set():
        try:
            time.sleep(8)
            if not _user_present:
                continue
            if time.time() - _last_user_ts < 30:
                continue
            if random.random() < 0.25:
                line = _generate_proactive_line()
                pretty("Scarlet", line)
        except Exception:
            traceback.print_exc()
            time.sleep(5)

# ---- camera overlay window ----
_cv_window_name = "Scarlet-Cam"
def _camera_overlay_loop(stop_event):
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("Camera not available for overlay")
        return
    cv2.namedWindow(_cv_window_name, cv2.WINDOW_NORMAL)
    cv2.resizeWindow(_cv_window_name, 260, 180)
    try:
        screen_w = 1920
        screen_h = 1080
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
        small = cv2.resize(frame, (260, 180))
        cv2.rectangle(small, (0,0), (259,179), (200,100,180), 2)
        cv2.putText(small, OWNER_NAME, (8,16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 1)
        cv2.imshow(_cv_window_name, small)
        key = cv2.waitKey(1)
        if key == 27:
            break
    cap.release()
    try:
        cv2.destroyWindow(_cv_window_name)
    except Exception:
        pass


# ---- primary mic loop (main runtime) ----
def mic_loop(stop_event: threading.Event): # <-- GUI se stop_event lega
    global _last_user_ts, _user_present
    pretty("Scarlet", "🎤 Ready for your voice command, Sir!")

    cam_stop = threading.Event()
    cam_thread = threading.Thread(target=_camera_overlay_loop, args=(cam_stop,), daemon=True)
    cam_thread.start()

    _proactive_stop.clear()
    p_thread = threading.Thread(target=_proactive_thread_func, daemon=True)
    p_thread.start()

    try:
        with sd.RawInputStream(samplerate=16000, channels=1, dtype='int16', callback=callback):
            while not stop_event.is_set(): # <-- GUI se stop signal check karega
                try:
                    data = audio_q.get(timeout=0.2) # Timeout add kiya
                except queue.Empty:
                    continue # Loop ko chalu rakhega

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

                raw_text = text
                if any('\u0900' <= ch <= '\u097F' for ch in raw_text):
                    try:
                        raw_text = translator.translate(raw_text, src='hi', dest='en').text
                    except Exception:
                        pass

                pretty("User", text, speak_flag=False)

                if any(k in text.lower() for k in ["stop", "exit", "band ho ja"]):
                    pretty("Scarlet", "Theek hai Sir, Scarlet band ho rahi hai.")
                    break

                # ---- CAMERA KEYWORD FIX ----
                qlower = text.lower()
                raw_qlower = raw_text.lower()

                vision_keywords = [
                    "dekho", "dekhiye", "kya dikh raha", "look", "see",
                    "what am i", "what is this", "ye kya hai",
                    "mere haath mein", "on the table", "in my hand",
                    "kaisa lag raha", "how do i look",
                    "kya pehna", "pehna kya", "kapda", "kapde", "shirt", "dress",
                    "pahne hain", "pahna hai", "what am i wearing", "my clothes",
                    "colour", "rang", "color", "kaun se color"
                ]
                
                local_cam_keywords = [
                    "lighting", "light", "dark", "room", "mausam", "ujala", "roshni",
                    "koi aur", "who else", "someone else", "kitne log", "other person",
                    # ⭐️ SYNTAX FIX YAHAN HAI
                    "chashme", "glasses", "ankh", "visibility", "face clear", "saaf"
                ]
                # ---------------------------------

                is_vision_query = any(kw in qlower or kw in raw_qlower for kw in vision_keywords)
                is_local_cam_query = any(kw in qlower or kw in raw_qlower for kw in local_cam_keywords)

                if is_vision_query:
                    pretty("Scarlet", "Theek hai Sir, main camera mein dekh rahi hoon...", speak_flag=True)
                    try:
                        frame = _capture_frame(timeout=1.5)
                        if frame is None:
                            pretty("Scarlet", "Camera se image nahi mil paayi.")
                            continue
                        resp = answer_visual_question(frame, text)
                        pretty("Scarlet", resp)
                        continue
                    except Exception as e:
                        print("Visual query error:", e)
                        pretty("Scarlet", "Camera se jawaab dene mein error aa gaya.")
                
                elif is_local_cam_query:
                    try:
                        resp = camera_inspect_and_answer(text)
                        pretty("Scarlet", resp)
                        continue
                    except Exception as e:
                        print("Local Camera query error:", e)

                ans = best_answer(text)
                if ans:
                    pretty("Scarlet", ans)
                else:
                    try:
                        resp = ask_gemini(enforce_persona(text))
                        if isinstance(resp, dict):
                            resp = resp.get('text', str(resp))
                        resp = str(resp).replace("I was created by", f"I belong to {OWNER_NAME}").replace("I am an AI", "Main Scarlet hoon")
                        pretty("Scarlet", resp)
                    except Exception:
                        pretty("Scarlet", "Maaf kijiye, main abhi online nahi ho paayi.")

    except KeyboardInterrupt:
        pass
    finally:
        _proactive_stop.set()
        cam_stop.set()
        time.sleep(0.2)

# ---- export names ----
__all__ = [
    'authenticate_face', 'listen_mic', 'best_answer', 'mic_loop', 'speak', 'pretty'
]


# =============================================================================
# --- ⭐️ NAYA ATTRACTIVE GUI CODE ⭐️ ---
# =============================================================================

class StdoutRedirector:
    """
    Ek class jo console (stdout) ke output ko GUI ke text box mein bhejti hai.
    """
    def __init__(self, text_widget):
        self.text_widget = text_widget

    def write(self, text):
        # GUI ko main thread se hi update karna zaroori hai
        self.text_widget.after(0, self.insert_text, text)

    def insert_text(self, text):
        try:
            self.text_widget.configure(state="normal")
            self.text_widget.insert(ctk.END, text)
            self.text_widget.see(ctk.END) # Auto-scroll
            self.text_widget.configure(state="disabled")
        except Exception:
            pass # Window band hone par error aa sakta hai

    def flush(self):
        # Is function ka hona zaroori hai
        pass


class ScarletGUI(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Scarlet AI Assistant")
        self.geometry("800x600")

        # Dark theme set karein
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # Layout configure karein (1 column, 2 rows)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # -- Output Text Box --
        self.textbox = ctk.CTkTextbox(
            self, 
            state="disabled", 
            font=("Arial", 16),
            wrap="word"
        )
        self.textbox.grid(row=0, column=0, columnspan=3, padx=15, pady=15, sticky="nsew")

        # -- Button Frame --
        self.button_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.button_frame.grid(row=1, column=0, columnspan=3, padx=15, pady=(0, 15), sticky="ew")
        self.button_frame.grid_columnconfigure((0, 1, 2), weight=1)

        # -- Start Button --
        self.start_button = ctk.CTkButton(
            self.button_frame, 
            text="🚀 Start Scarlet", 
            command=self.start_scarlet_thread,
            font=("Arial", 16, "bold"),
            height=45
        )
        self.start_button.grid(row=0, column=0, padx=5, pady=5, sticky="ew")

        # -- Stop Button --
        self.stop_button = ctk.CTkButton(
            self.button_frame, 
            text="🛑 Stop", 
            command=self.stop_scarlet, 
            state="disabled",
            font=("Arial", 16, "bold"),
            height=45,
            fg_color="#D32F2F",  # Red
            hover_color="#B71C1C" # Darker Red
        )
        self.stop_button.grid(row=0, column=1, padx=5, pady=5, sticky="ew")

        # -- Exit Button --
        self.exit_button = ctk.CTkButton(
            self.button_frame, 
            text="Exit", 
            command=self.exit_app,
            font=("Arial", 16, "bold"),
            height=45,
            fg_color="#757575",  # Gray
            hover_color="#424242" # Darker Gray
        )
        self.exit_button.grid(row=0, column=2, padx=5, pady=5, sticky="ew")

        # -- Threading ke liye Event --
        self.stop_event = threading.Event()
        self.scarlet_thread = None

        # -- Console output ko GUI par redirect karein --
        sys.stdout = StdoutRedirector(self.textbox)
        
        # Window band karne par exit_app function call ho
        self.protocol("WM_DELETE_WINDOW", self.exit_app)

        print("🩶 🌷 Scarlet Started — Ready to Assist You!\n")
        print("🩶 👉 Press 'Start Scarlet' to begin voice recognition.\n")

    def start_scarlet_thread(self):
        """Scarlet ko ek naye thread mein start karta hai."""
        if self.scarlet_thread and self.scarlet_thread.is_alive():
            print("Scarlet is already running!\n")
            return

        self.start_button.configure(state="disabled", text="Running...")
        self.stop_button.configure(state="normal")
        self.stop_event.clear() # Event ko reset karein

        # Thread start karein
        self.scarlet_thread = threading.Thread(target=self.run_scarlet, daemon=True)
        self.scarlet_thread.start()

    def run_scarlet(self):
        """
        Ye function worker thread mein chalta hai.
        Ye authentication aur mic loop ko handle karta hai.
        """
        try:
            print("💫 ✨ Initializing Scarlet system...\n")
            print("🩶 📸 Checking user identity...\n")
            
            # Ab ye function isi file mein hai
            ok = authenticate_face() 
            
            if ok:
                print("🎙️ 🎙️ Scarlet is now listening... Speak anytime.\n")
                # Mic loop ko stop_event pass karein
                mic_loop(self.stop_event) 
                
                if self.stop_event.is_set():
                    print("\n🛑 Scarlet has been stopped by user.\n")
                else:
                    print("\n🛑 Scarlet has stopped listening.\n")
            else:
                print("🚨 ❌ Authentication failed. Access denied.\n")

        except Exception as e:
            print(f"\n--- AN UNEXPECTED ERROR OCCURRED ---\n")
            print(f"Error: {e}\n")
            print(f"{traceback.format_exc()}\n")
            print(f"--------------------------------------\n")
        
        # Jab thread khatm ho, buttons ko reset karein
        self.start_button.configure(state="normal", text="🚀 Start Scarlet")
        self.stop_button.configure(state="disabled")

    def stop_scarlet(self):
        """Stop button dabaane par thread ko signal bhejta hai."""
        if self.scarlet_thread and self.scarlet_thread.is_alive():
            print("\n🛑 Sending stop signal to Scarlet... Please wait.\n")
            self.stop_event.set() # Thread ko rukne ka signal dein
            self.stop_button.configure(state="disabled", text="Stopping...")
        else:
            print("\nScarlet is not running.\n")

    def exit_app(self):
        """App ko poori tarah band karta hai."""
        print("\n👋 Exiting application... Goodbye!\n")
        self.stop_scarlet() # Pehle thread ko stop karne ki koshish karein
        self.destroy()      # GUI window band karein
        sys.stdout = sys.__stdout__ # Console output ko reset karein
        os._exit(0) # Program ko force exit karein

# ---- Ab program yahan se start hoga ----
if __name__ == "__main__":
    app = ScarletGUI()
    app.mainloop()