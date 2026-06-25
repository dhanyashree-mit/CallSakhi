import os
from pymongo import MongoClient
import certifi
from dotenv import load_dotenv

load_dotenv()

MONGODB_URI = os.getenv("MONGODB_URI")
DB_NAME = "redrob"

client = None

def get_db():
    global client
    if not client:
        try:
            client = MongoClient(
                MONGODB_URI,
                tls=True,
                tlsCAFile=certifi.where(),
                tlsAllowInvalidCertificates=True,
                serverSelectionTimeoutMS=5000
            )
            # Ping to check connection
            client.admin.command('ping')
        except Exception as e:
            print(f"[DB ERROR] Could not connect to MongoDB: {e}")
            return None
    return client[DB_NAME]

def save_application(candidate_data):
    try:
        db = get_db()
        if db is not None:
            db.applications.insert_one(candidate_data)
            print(f"[DB] Saved application for {candidate_data.get('phone', 'Unknown')}")
    except Exception as e:
        print(f"[DB ERROR] Failed to save application: {e}")

def get_candidate_profile(phone_number):
    try:
        db = get_db()
        if db is not None:
            profile = db.applications.find_one(
                {"phone": phone_number},
                sort=[("timestamp", -1)] # Get most recent
            )
            if profile:
                # Remove ObjectId to make it JSON serializable if needed
                profile.pop("_id", None)
            return profile
    except Exception as e:
        print(f"[DB ERROR] Failed to fetch profile: {e}")
    return None

def save_message(call_sid, speaker, message):
    # Optional: Log conversations to MongoDB instead of Supabase
    try:
        db = get_db()
        if db is not None:
            db.call_messages.insert_one({
                "call_sid": call_sid,
                "speaker": speaker,
                "message": message,
                "timestamp": __import__("datetime").datetime.now(__import__("datetime").timezone.utc)
            })
    except Exception as e:
        print(f"[DB ERROR] Failed to save {speaker} message: {e}")

def get_conversation_history(call_sid):
    try:
        db = get_db()
        if db is not None:
            cursor = db.call_messages.find({"call_sid": call_sid}).sort("timestamp", 1)
            return list(cursor)
    except Exception as e:
        print(f"[DB ERROR] Failed to fetch conversation history: {e}")
    return []