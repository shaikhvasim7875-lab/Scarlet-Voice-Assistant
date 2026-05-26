import os, sys, time, json, threading, asyncio, queue, cv2, ssl, certifi, tempfile
import face_recognition, edge_tts, sounddevice as sd, soundfile as sf, vosk
from difflib import SequenceMatcher
from pymongo.mongo_client import MongoClient
from pymongo.server_api import ServerApi
from utils import ask_gemini
from googletrans import Translator

# ---- SSL Fix ----
os.environ["PYTHONHTTPSVERIFY"] = "0"
ssl._create_default_https_context = lambda: ssl.create_default_context(cafile=certifi.where())

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SAMPLES_DIR = os.path.join(BASE_DIR, "voice&face_samples")

# Reference face images
REFERENCE_FACE_IMAGES = [
    os.path.join(SAMPLES_DIR, "vasimwithgalss.jpg")
]

QA_FILE = os.path.join(BASE_DIR, "data", "qa.json")
FACE_TOLERANCE = 0.8

with open(QA_FILE, encoding="utf-8") as f:
    QA = json.load(f)

MONGO = "mongodb+srv://shaikhwasim7875:vasimshaikh2005@vasim.ys8sppj.mongodb.net/?retryWrites=true&w=majority"
try:
    mongo_client = MongoClient(MONGO, server_api=ServerApi("1"))
    mongo_client.admin.command("ping")
    print("✅ MongoDB Connected!")
    db = mongo_client["scarlet"]
    QA.extend(list(db["qa"].find({}, {"_id": 0})))
except Exception as e:
    print(f"❌ MongoDB Error: {e}")

translator = Translator()

# ---------- SMART TTS (Hindi + English Mix + Safe) ----------
def speak(text):
    async def run():
        try:
            # Detect language type
            is_hindi = any('\u0900' <= ch <= '\u097F' for ch in text)
            voice = "hi-IN-SwaraNeural" if is_hindi else "en-IN-NeerjaNeural"
            communicate = edge_tts.Communicate(text, voice)

            # Use temporary file to prevent PermissionError
            with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as tmp:
                temp_path = tmp.name

            await communicate.save(temp_path)
            data, sr = sf.read(temp_path, dtype="float32")
            sd.play(data, sr)
            sd.wait()

            # Safe delete
            for _ in range(3):
                try:
                    os.remove(temp_path)
                    break
                except PermissionError:
                    time.sleep(0.3)

        except Exception as e:
            print(f"TTS Error: {e}")

    threading.Thread(target=lambda: asyncio.run(run()), daemon=True).start()


# ---------- PRETTY PRINT ----------
def pretty(who, text, speak_flag=True):
    color = "\033[35m" if who == "Scarlet" else "\033[36m"
    print(f"{color}{who}:\033[0m {text}")
    if who == "Scarlet" and speak_flag:
        speak(text)


# ---------- FACE CAPTURE ----------
def capture_face(temp_file="temp_face.jpg"):
    pretty("Scarlet", "📸 Camera ke saamne apna chehra layein...")
    cam = cv2.VideoCapture(0)
    time.sleep(1)
    ret, frame = cam.read()
    cam.release()
    if not ret:
        pretty("Scarlet", "⚠️ Camera capture failed!")
        return None
    cv2.imwrite(temp_file, frame)
    return temp_file


# ---------- FACE MATCH ----------
def face_matches(input_img, reference_imgs, tolerance=FACE_TOLERANCE):
    try:
        inp_encs = face_recognition.face_encodings(face_recognition.load_image_file(input_img))
        if not inp_encs:
            pretty("Scarlet", "Face encode nahi hua.")
            return False
        inp_enc = inp_encs[0]
        for ref in reference_imgs:
            ref_encs = face_recognition.face_encodings(face_recognition.load_image_file(ref))
            for r in ref_encs:
                if face_recognition.compare_faces([r], inp_enc, tolerance=tolerance)[0]:
                    pretty("Scarlet", f"Face matched with {os.path.basename(ref)}")
                    return True
        return False
    except Exception as e:
        pretty("Scarlet", f"Face error: {e}")
        return False


# ---------- AUTHENTICATE ----------
def authenticate_face():
    tmp = capture_face()
    if not tmp:
        sys.exit(1)
    matched = face_matches(tmp, REFERENCE_FACE_IMAGES)
    os.remove(tmp)
    if matched:
        pretty("Scarlet", "✨ Face matched! Welcome back Wasim Sir!")
        return True
    else:
        pretty("Scarlet", "❌ Face mismatch. Scarlet band ho rahi hai.")
        sys.exit(1)


# ---------- VOSK MODELS ----------
EN_MODEL = os.path.join(BASE_DIR, "model", "vosk-model-en-in-0.5")
HI_MODEL = os.path.join(BASE_DIR, "model", "vosk-model-hi-0.22")
try:
    model_en = vosk.Model(EN_MODEL)
    model_hi = vosk.Model(HI_MODEL)
    rec_en = vosk.KaldiRecognizer(model_en, 16000)
    rec_hi = vosk.KaldiRecognizer(model_hi, 16000)
except:
    model_en = model_hi = rec_en = rec_hi = None


# ---------- MIC ----------
audio_q = queue.Queue()

def callback(indata, frames, timeinfo, status):
    if status:
        print("Audio status:", status)
    audio_q.put(bytes(indata))


# ---------- MIC LOOP ----------
def mic_loop():
    pretty("Scarlet", "🎤 Ready for your voice command, Sir!")
    with sd.RawInputStream(samplerate=16000, channels=1, dtype='int16', callback=callback):
        last_ans = ""
        while True:
            data = audio_q.get()
            if rec_en.AcceptWaveform(data) or rec_hi.AcceptWaveform(data):
                txt_e = json.loads(rec_en.Result()).get("text", "")
                txt_h = json.loads(rec_hi.Result()).get("text", "")
                said = txt_e if len(txt_e) > len(txt_h) else txt_h
                said = said.strip()

                # Translate Hindi → English if needed
                if any('\u0900' <= ch <= '\u097F' for ch in said):
                    try:
                        said = translator.translate(said, src='hi', dest='en').text
                    except Exception:
                        pass

                if not said:
                    continue
                pretty("User", said, speak_flag=False)
                l = said.lower()

                # Stop commands
                if any(k in l for k in ["stop", "exit", "band ho ja"]):
                    pretty("Scarlet", "Theek hai Sir, Scarlet band ho rahi hai.")
                    break

                # Get AI Response
                ans = ask_gemini(said)

                # Avoid repeating same answer
                if ans != last_ans:
                    last_ans = ans
                    pretty("Scarlet", ans)


# ---------- MAIN ----------
if __name__ == "__main__":
    pretty("Scarlet", "🌸 Scarlet system starting...")
    if authenticate_face():
        mic_loop()
