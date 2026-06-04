import os
import httpx
from dotenv import load_dotenv

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")

_headers = {
    "apikey": SUPABASE_KEY,
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "Content-Type": "application/json",
    "Prefer": "return=minimal",
}

def save_message(call_sid, speaker, message):
    try:
        data = {
            "call_sid": call_sid,
            "speaker": speaker,
            "message": message,
        }
        url = f"{SUPABASE_URL}/rest/v1/call_messages"
        response = httpx.post(url, json=data, headers=_headers)
        response.raise_for_status()
        print(f"[DB] Saved {speaker} message")
    except Exception as e:
        print(f"[DB ERROR] Failed to save {speaker} message to Supabase: {e}")

def get_conversation_history(call_sid):
    try:
        headers = {
            "apikey": SUPABASE_KEY,
            "Authorization": f"Bearer {SUPABASE_KEY}",
            "Content-Type": "application/json",
        }
        url = f"{SUPABASE_URL}/rest/v1/call_messages?call_sid=eq.{call_sid}&order=id.asc"
        response = httpx.get(url, headers=headers)
        response.raise_for_status()
        return response.json()
    except Exception as e:
        print(f"[DB ERROR] Failed to fetch conversation history from Supabase: {e}")
        return []