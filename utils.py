# utils.py - SCARLET FINAL ONLINE API CORE

import google.generativeai as genai
import json

# ⭐️ KEY INSERTED:
genai.configure(api_key="AIzaSyALau6aEuVeqwdnR8Ias9SgwZurErmyqsw")
OWNER_NAME = "Wasim Sir"

# ⭐️ PERSONA LOGIC
SCARLET_PERSONA = """
You are Scarlet. You belong to Wasim Sir.
You respond in Romanized Hindi (Hinglish).
"""

def enforce_persona(prompt):
    return SCARLET_PERSONA + "\nUser: " + prompt

# ---------------- ONLINE ANSWER FUNCTION ----------------
# utils.py mein Line 15 par jaayein (ya jahaan model define hai)

def ask_gemini(prompt):
    try:
        # ⭐️ FIX: Model name ko 'gemini-pro' se 'gemini-1.0-pro' kiya
        model = genai.GenerativeModel("gemini-1.0-pro") 
        
        full_prompt = enforce_persona(prompt)
        # ... (baaki code wahi rahega) ...
        response = model.generate_content(full_prompt)

        if hasattr(response, "text"):
            resp_text = str(response.text).replace("I was created by", f"I belong to {OWNER_NAME}")
            return resp_text.strip()
        return "Sir, online jawaab nahi mila."

    except Exception as e:
        # Ismein error hoga agar API block hai, lekin yeh code crash nahi karega.
        print(f"Text query error: {e}")
        return "Maaf kijiye Sir, online server se jawaab nahi mil paaya."