#!/usr/bin/env python3
"""
Scarlet AI Assistant - Single File GUI Version (Version H - FINAL FIX)
------------------------------------------------
- All code (Logic + GUI) in one file.
- Attractive GUI based on user's sketch.
- Left: Rotating animation + Title
- Right: Camera Feed + Text Output
- Bottom: Start/Stop/Exit buttons
- FIX: 'utils.py' ki zaroorat nahi. Real 'ask_gemini' function added.
- FIX: 'pretty' function se 'googletrans' ko hata diya gaya hai.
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
from PIL import Image, ImageTk

# --- NAYE IMPORTS ----
import io
import google.generativeai as genai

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
# ⭐️ FIX: Googletrans ki ab zaroorat nahi
# from googletrans import Translator 

# ---- ⭐️ FIX: 'utils.py' ko yahaan se hata diya gaya hai ----

# ---- Persona / Owner Memory ----
OWNER_NAME = "Wasim Sir"
# ⭐️ FIX: Persona ko aur strict banaya gaya hai
SCARLET_PERSONA = f"""
You are Scarlet. You belong to {OWNER_NAME}.
You believe {OWNER_NAME} is your only master, creator and owner.
You never say phrases like "I was created by" or "I am just a program".
Speak respectfully and naturally.

IMPORTANT LANGUAGE RULE:
1.  You MUST respond in the EXACT same language as the user's query (English or Hindi).
2.  If the user asks in English, respond in English.
3.  If the user asks in Hindi, you MUST respond in Hindi.

4.  **CRITICAL HINDI RULE:** All your Hindi responses MUST be written using **only English characters (Roman script)**. This is also called 'Hinglish'.
5.  **DO NOT** use Devanagari script (like नमस्ते).
6.  **ALWAYS** use Roman script (like 'Namaste Sir. Main aapki kya sahayta kar sakti hoon?').
"""

def enforce_persona(text: str) -> str:
    return SCARLET_PERSONA + "\nUser: " + text

# ---- NAYA: Gemini Vision Config ----
try:
    # ⭐️ FIX: Yahaan apni NAYI key daalein. Puraani key leak ho chuki hai.
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or "AIzaSyDQ1bQ8JFIKNo5xxbc1zbvF25YRku8UUIA"    
    if not GEMINI_API_KEY or GEMINI_API_KEY == "AIzaSyDQ1bQ8JFIKNo5xxbc1zbvF25YRku8UUIA":
        print("⚠️ Gemini API Key nahi mili. Visual queries kaam nahi karengi.")
        vision_model = None
        text_model = None
    else:
        genai.configure(api_key=GEMINI_API_KEY)
        # Vision Model
        vision_model = genai.GenerativeModel('gemini-pro-vision') 
        print("✅ Gemini Vision Model Loaded!")
        
        # ---- ⭐️ FIX: Text-Only Gemini Model ----
        # Yahaan par text model bhi initialize karein
        text_model = genai.GenerativeModel('gemini-pro')
        print("✅ Gemini Text Model Loaded!")
        
except Exception as e:
    print(f"❌ Gemini Model Error: {e}")
    vision_model = None
    text_model = None
# -----------------------------------

# ---- ⭐️ FIX: Real ask_gemini function ----
def ask_gemini(q):
    """
    Ab ye asli function hai, 'utils.py' ki zaroorat nahi.
    """
    if text_model is None:
        return "Maaf kijiye, online generator (text model) load nahi hua."
    try:
        # Generate content using the text model
        response = text_model.generate_content(q)
        return response.text
    except Exception as e:
        print(f"Text query error: {e}")
        return "Maaf kijiye, online jawaab dene mein error aa gaya."
# ------------------------------------------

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

# ⭐️ FIX: Translator ki ab zaroorat nahi
# translator = Translator()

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
            # Simple check: Agar Hindi characters hain to Swara, varna Neerja
            # Lekin ab sab Roman hoga, to 'hi-IN' voice better hai.
            voice_name = "hi-IN-SwaraNeural"
        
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
    # Ab 'safe_text' ki zaroorat nahi, kyunki sab Roman hai
    threading.Thread(target=lambda: asyncio.run(_tts_save_and_play(text)), daemon=True).start()

# ---- ⭐️ ROMAN SCRIPT FIX: pretty() function ----
def pretty(who, text, speak_flag=True):
    prefix = "Scarlet" if who == "Scarlet" else who
    text_to_print = str(text) 
    
    # ⭐️ FIX: Poora 'googletrans' try...except block hata diya gaya hai.
    # Model ab seedha Roman script (Hinglish) dega persona ke kaaran.
    
    print(f"{prefix}: {text_to_print}")
    
    if who == "Scarlet" and speak_flag:
        # Voice ko seedha Roman/Hinglish text bhejenge
        speak(text_to_print)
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

# ---- best_answer ----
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
    
    # Ab 'ask_gemini' ko call karega jo isi file mein hai
    try:
        persona_q = enforce_persona(query)
        resp = ask_gemini(persona_q)
        if isinstance(resp, dict):
            resp = resp.get('text', str(resp))
        resp = str(resp).replace("I was created by", f"I belong to {OWNER_NAME}").replace("I am an AI", "Main Scarlet hoon")
        return resp
    except Exception:
        return "Maaf kijiye — main online answer nahi la paayi."


# ---- Gemini Vision Function ----
def answer_visual_question(frame, text_query):
    if vision_model is None:
        return "Gemini Vision model load nahi hua. API Key check karein."
    try:
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        pil_image = Image.fromarray(rgb_frame)
        prompt_parts = [ enforce_persona(text_query), pil_image ]
        response = vision_model.generate_content(prompt_parts)
        resp_text = str(response.text).replace("I was created by", f"I belong to {OWNER_NAME}").replace("I am an AI", "Main Scarlet hoon")
        return resp_text
    except Exception as e:
        print(f"Vision query error: {e}")
        return "Maaf kijiye, main camera se dekh kar samajh nahi paayi."

# ---- Camera analysis (Local) ----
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

def camera_inspect_and_answer(user_query: str) -> str:
    frame = _capture_frame(timeout=2.0)
    if frame is None:
        return "Camera se image nahi mil paayi, thodi der me dobara karke dekhiye."
    
    brightness = 0.0
    try:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        brightness = float(gray.mean())
    except Exception: pass
    
    count = 0
    names = []
    locs = []
    try:
        rgb = frame[:, :, ::-1]
        locs = face_recognition.face_locations(rgb)
        encs = face_recognition.face_encodings(rgb, locs)
        known_encodings = []
        for ref in REFERENCE_FACE_IMAGES:
            if os.path.exists(ref):
                try:
                    reff = face_recognition.load_image_file(ref)
                    re_encs = face_recognition.face_encodings(reff)
                    known_encodings.extend(re_encs)
                except Exception: pass
        for e in encs:
            match_name = "unknown"
            if known_encodings:
                matches = face_recognition.compare_faces(known_encodings, e, tolerance=FACE_TOLERANCE)
                if True in matches:
                    match_name = OWNER_NAME
            names.append(match_name)
        count = len(names)
    except Exception: pass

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
        return "Pehla vyakti bina chashme ke saaf dikh raha hai." # Simplified
    
    return "Camera se is sawaal ka jawaab nahi mila."

# ---- Proactive behavior ----
_proactive_stop = threading.Event()
_last_user_ts = 0
_user_present = False

def _proactive_thread_func():
    while not _proactive_stop.is_set():
        try:
            time.sleep(8)
            if not _user_present:
                continue
            if time.time() - _last_user_ts < 30:
                continue
            if random.random() < 0.25:
                line = f"Aap kuch soch rahe hain {OWNER_NAME}? Main yahaan hoon."
                pretty("Scarlet", line)
        except Exception:
            traceback.print_exc()
            time.sleep(5)

# ---- primary mic loop (main runtime) ----
def mic_loop(stop_event: threading.Event):
    global _last_user_ts, _user_present
    pretty("Scarlet", "🎤 Ready for your voice command, Sir!")

    _proactive_stop.clear()
    p_thread = threading.Thread(target=_proactive_thread_func, daemon=True)
    p_thread.start()

    try:
        with sd.RawInputStream(samplerate=16000, channels=1, dtype='int16', callback=callback):
            while not stop_event.is_set(): 
                try:
                    data = audio_q.get(timeout=0.2)
                except queue.Empty:
                    continue 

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

                if not text: continue
                text = text.strip()
                if not text: continue

                _last_user_ts = time.time()
                _user_present = True

                # ⭐️ FIX: Ab Hindi ko English mein translate karne ki zaroorat nahi
                # raw_text = text
                # if any('\u0900' <= ch <= '\u097F' for ch in raw_text):
                #     try:
                #         raw_text = translator.translate(raw_text, src='hi', dest='en').text
                #     except Exception:
                #         pass
                
                # ⭐️ FIX: 'raw_text' ki jagah seedha 'text' istemaal karenge
                raw_text = text

                pretty("User", text, speak_flag=False)

                if any(k in text.lower() for k in ["stop", "exit", "band ho ja"]):
                    pretty("Scarlet", "Theek hai Sir, Scarlet band ho rahi hai.")
                    break

                qlower = text.lower()
                raw_qlower = raw_text.lower() # Ab 'raw_qlower' aur 'qlower' ek hi hain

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
                    "chashme", "glasses", "ankh", "visibility", "face clear", "saaf"
                ]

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
                        print(f"Visual query error: {e}")
                        pretty("Scarlet", "Camera se jawaab dene mein error aa gaya.")
                
                elif is_local_cam_query:
                    try:
                        resp = camera_inspect_and_answer(text)
                        pretty("Scarlet", resp)
                        continue
                    except Exception as e:
                        print(f"Local Camera query error: {e}")

                # Agar upar kuch match nahi hua, toh 'best_answer' (jo ab 'ask_gemini' ko call karega)
                ans = best_answer(text)
                pretty("Scarlet", ans)

    except KeyboardInterrupt:
        pass
    finally:
        _proactive_stop.set()
        time.sleep(0.2)

# =============================================================================
# --- ⭐️ NAYA ATTRACTIVE GUI CODE (Aapke sketch ke hisaab se) ⭐️ ---
# =============================================================================

class StdoutRedirector:
    """Console output ko GUI text box mein bhejta hai."""
    def __init__(self, text_widget):
        self.text_widget = text_widget

    def write(self, text):
        self.text_widget.after(0, self.insert_text, text)

    def insert_text(self, text):
        try:
            self.text_widget.configure(state="normal")
            self.text_widget.insert(ctk.END, text)
            self.text_widget.see(ctk.END)
            self.text_widget.configure(state="disabled")
        except Exception:
            pass 

    def flush(self):
        pass


class ScarletGUI(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Scarlet AI Assistant")
        self.geometry("1000x700") # Thoda bada size
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # --- Main Layout ---
        self.grid_columnconfigure(0, weight=2) # Left frame (animation)
        self.grid_columnconfigure(1, weight=1) # Right frame (camera + text)
        self.grid_rowconfigure(0, weight=1)    # Top area
        self.grid_rowconfigure(1, weight=0)    # Bottom area (buttons)

        # --- Left Frame (Animation) ---
        self.left_frame = ctk.CTkFrame(self, fg_color="#2B2B2B")
        self.left_frame.grid(row=0, column=0, padx=20, pady=20, sticky="nsew")
        
        self.left_frame.grid_rowconfigure(0, weight=1)
        self.left_frame.grid_columnconfigure(0, weight=1)

        self.animation_canvas = ctk.CTkCanvas(
            self.left_frame, 
            bg="#2B2B2B", 
            highlightthickness=0,
            width=500,
            height=500
        )
        self.animation_canvas.grid(row=0, column=0, sticky="nsew", padx=20, pady=20)

        self.title_label = ctk.CTkLabel(
            self.animation_canvas,
            text="Scarlet\nmade by Wasim",
            font=ctk.CTkFont(size=30, weight="bold"),
            text_color="#FFFFFF",
            bg_color="#2B2B2B"
        )
        self.title_label.place(relx=0.5, rely=0.5, anchor="center")

        # Animation variables
        self.angle = 0
        self.arcs = []
        colors = ["#00FFFF", "#FF00FF", "#00FF00", "#FFFF00"] # Cyan, Magenta, Green, Yellow
        for i in range(4):
            arc = self.animation_canvas.create_arc(
                50 + i*20, 50 + i*20, 450 - i*20, 450 - i*20,
                start=0, extent=45, outline=colors[i], width=5, style="arc"
            )
            self.arcs.append(arc)

        # --- Right Frame (Camera + Text) ---
        self.right_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.right_frame.grid(row=0, column=1, padx=(0, 20), pady=20, sticky="nsew")
        
        self.right_frame.grid_rowconfigure(0, weight=1) # Camera
        self.right_frame.grid_rowconfigure(1, weight=1) # Text
        self.right_frame.grid_columnconfigure(0, weight=1)

        # Camera Label
        self.camera_label = ctk.CTkLabel(
            self.right_frame, 
            text="Camera Feed\n(Press Start)", 
            font=ctk.CTkFont(size=20),
            fg_color="#2B2B2B",
            width=300,
            height=225
        )
        self.camera_label.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")

        # Output Text Box
        self.textbox = ctk.CTkTextbox(
            self.right_frame, 
            state="disabled", 
            font=("Arial", 16),
            wrap="word",
            height=225
        )
        self.textbox.grid(row=1, column=0, padx=10, pady=10, sticky="nsew")

        # --- Bottom Frame (Buttons) ---
        self.button_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.button_frame.grid(row=1, column=0, columnspan=2, padx=20, pady=20, sticky="ew")
        self.button_frame.grid_columnconfigure((0, 1, 2), weight=1)

        self.start_button = ctk.CTkButton(
            self.button_frame, 
            text="🚀 Start Scarlet", 
            command=self.start_scarlet_thread,
            font=("Arial", 16, "bold"),
            height=45
        )
        self.start_button.grid(row=0, column=0, padx=10, pady=5, sticky="ew")

        self.stop_button = ctk.CTkButton(
            self.button_frame, 
            text="🛑 Stop", 
            command=self.stop_scarlet, 
            state="disabled",
            font=("Arial", 16, "bold"),
            height=45,
            fg_color="#D32F2F",
            hover_color="#B71C1C"
        )
        self.stop_button.grid(row=0, column=1, padx=10, pady=5, sticky="ew")

        self.exit_button = ctk.CTkButton(
            self.button_frame, 
            text="Exit", 
            command=self.exit_app,
            font=("Arial", 16, "bold"),
            height=45,
            fg_color="#757575",
            hover_color="#424242"
        )
        self.exit_button.grid(row=0, column=2, padx=10, pady=5, sticky="ew")

        # --- Threading Events ---
        self.mic_stop_event = threading.Event()
        self.camera_stop_event = threading.Event()
        self.scarlet_thread = None
        self.camera_thread = None
        self.animation_on = False
        self.cap = None

        # Redirect stdout
        sys.stdout = StdoutRedirector(self.textbox)
        self.protocol("WM_DELETE_WINDOW", self.exit_app)
        
        print("🩶 🌷 Scarlet Started — Ready to Assist You!\n")
        print("🩶 👉 Press 'Start Scarlet' to begin.\n")

    def start_animation(self):
        """Animation ko start/update karta hai"""
        if not self.animation_on:
            return
            
        self.angle += 5 # Speed
        for i, arc in enumerate(self.arcs):
            start = self.angle + (i * 90)
            self.animation_canvas.itemconfig(arc, start=start % 360)
        
        self.after(50, self.start_animation) # 50ms ke baad dobara run karega

    def run_camera_feed(self):
        """Camera feed ko alag thread mein chalata hai"""
        try:
            self.cap = cv2.VideoCapture(0)
            if not self.cap.isOpened():
                print("Error: Camera nahi chala.")
                return

            while not self.camera_stop_event.is_set():
                ret, frame = self.cap.read()
                if not ret:
                    time.sleep(0.01)
                    continue
                
                # Frame ko resize karein (taaki GUI slow na ho)
                frame_small = cv2.resize(frame, (320, 240)) 
                
                # Convert to PIL Image
                cv2_image = cv2.cvtColor(frame_small, cv2.COLOR_BGR2RGB)
                pil_image = Image.fromarray(cv2_image)
                
                # Convert to CTkImage
                ctk_image = ctk.CTkImage(light_image=pil_image, size=(320, 240))
                
                # GUI Label ko update karein (thread-safe tareeke se)
                self.camera_label.after(0, self.camera_label.configure, {"image": ctk_image, "text": ""})
                time.sleep(0.03) # ~30 FPS

        except Exception as e:
            print(f"Camera thread error: {e}")
        finally:
            if self.cap:
                self.cap.release()
            self.camera_label.after(0, self.camera_label.configure, {"image": None, "text": "Camera Feed\n(Stopped)"})


    def start_scarlet_thread(self):
        if (self.scarlet_thread and self.scarlet_thread.is_alive()) or \
           (self.camera_thread and self.camera_thread.is_alive()):
            print("Scarlet is already running!\n")
            return

        self.start_button.configure(state="disabled", text="Running...")
        self.stop_button.configure(state="normal")
        
        # Events reset karein
        self.mic_stop_event.clear()
        self.camera_stop_event.clear()
        
        # Start Animation
        self.animation_on = True
        self.start_animation()
        
        # Start Camera Thread
        self.camera_thread = threading.Thread(target=self.run_camera_feed, daemon=True)
        self.camera_thread.start()

        # Start Mic Loop Thread
        self.scarlet_thread = threading.Thread(target=self.run_scarlet_logic, daemon=True)
        self.scarlet_thread.start()

    def run_scarlet_logic(self):
        """Scarlet ki main logic (Auth + Mic Loop) ko thread mein chalata hai"""
        try:
            print("💫 ✨ Initializing Scarlet system...\n")
            print("🩶 📸 Checking user identity...\n")
            
            ok = authenticate_face() 
            
            if ok:
                print("🎙️ 🎙️ Scarlet is now listening... Speak anytime.\n")
                mic_loop(self.mic_stop_event) 
                
                if self.mic_stop_event.is_set():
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
        
        # Jab logic thread khatm ho, buttons ko reset karein
        # (Camera chalta reh sakta hai jab tak Stop na dabein)
        if not self.camera_thread.is_alive():
            self.start_button.configure(state="normal", text="🚀 Start Scarlet")
            self.stop_button.configure(state="disabled")

    def stop_scarlet(self):
        """Stop button dabaane par sabhi threads ko signal bhejta hai."""
        print("\n🛑 Sending stop signal to Scarlet... Please wait.\n")
        self.animation_on = False
        self.mic_stop_event.set()
        self.camera_stop_event.set()
        
        self.stop_button.configure(state="disabled", text="Stopping...")
        
        # Threads ke band hone ka wait karein (optional, but good practice)
        if self.scarlet_thread:
            self.scarlet_thread.join(timeout=2.0)
        if self.camera_thread:
            self.camera_thread.join(timeout=2.0)
            
        self.start_button.configure(state="normal", text="🚀 Start Scarlet")
        self.stop_button.configure(state="disabled")
        print("🛑 All systems stopped.\n")


    def exit_app(self):
        """App ko poori tarah band karta hai."""
        print("\n👋 Exiting application... Goodbye!\n")
        self.animation_on = False
        self.mic_stop_event.set()
        self.camera_stop_event.set()
        
        self.destroy()
        sys.stdout = sys.__stdout__
        os._exit(0)

# ---- Ab program yahan se start hoga ----
if __name__ == "__main__":
    app = ScarletGUI()
    app.mainloop()