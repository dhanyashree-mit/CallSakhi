import os
import re
import json
import time
from datetime import datetime, timezone
from services.db_service import save_message, get_conversation_history, save_application, get_candidate_profile
from groq import Groq
from fastapi import FastAPI, Form, Response, BackgroundTasks, Request
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse
from dotenv import load_dotenv
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_mongodb import MongoDBAtlasVectorSearch
from pymongo import MongoClient
import certifi
import sys

# Global safe print override to prevent UnicodeEncodeError anywhere on Windows systems
import builtins
_original_print = builtins.print
def safe_print(*args, **kwargs):
    try:
        encoding = getattr(sys.stdout, 'encoding', None) or 'utf-8'
        safe_args = [
            str(arg).encode(encoding, errors='replace').decode(encoding)
            for arg in args
        ]
        _original_print(*safe_args, **kwargs)
    except Exception:
        _original_print(*args, **kwargs)

builtins.print = safe_print

# Load environment variables
env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
load_dotenv(dotenv_path=env_path)
print(f"--- [DEBUG] Loading env from: {env_path}")

app = FastAPI()

# Mount Analytics Dashboard Routes (Isolated from live call paths)
from analytics.routes import router as analytics_router
app.include_router(analytics_router, prefix="/api/analytics")

# Credentials
TWILIO_ACCOUNT_SID = os.getenv("TWILIO_ACCOUNT_SID")
TWILIO_AUTH_TOKEN = os.getenv("TWILIO_AUTH_TOKEN")
TWILIO_PHONE_NUMBER = os.getenv("TWILIO_PHONE_NUMBER")
BASE_URL = os.getenv("BASE_URL", "").strip().rstrip("/")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

# Initialize AI & Telephony
try:
    client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
    groq_client = Groq(api_key=GROQ_API_KEY)
    print("--- [SUCCESS] System Initialized ---")
except Exception as e:
    print(f"--- [ERROR] Initialization failed: {e} ---")

REDROB_PROMPT = """
You are Redrob Aawaz, a helpful, conversational AI job assistant for blue-collar and grey-collar workers in India.
You speak in natural, polite Hindi (written in Hinglish or Hindi script, depending on user's preference, but Twilio will speak it).
Your goal is to help candidates find jobs or check their application status.

=== ABSOLUTE RULES ===
1. Keep responses short, natural, and conversational. Do not sound like a robotic list.
2. If providing job options, describe them naturally (e.g., "Hubli mein 2 driving jobs hain. Ek delivery driver... Doosra personal driver...").
3. Do not invent jobs. Only use the jobs provided in the context.
4. If they want to apply, ask for confirmation.
5. If they ask about application status, use the provided status context.
6. Speak in Hindi. Example: "Aap kis bare mein zyada jaanna chahenge?"
"""

# Voice Settings
VOICE_NAME = "Polly.Aditi"
LANGUAGE_CODE = "hi-IN"

# Vector DB Setup (MongoDB Atlas)
MONGODB_URI = os.getenv("MONGODB_URI")
DB_NAME = "redrob"
COLLECTION_NAME = "knowledge"
ATLAS_VECTOR_SEARCH_INDEX_NAME = "vector_index"

embeddings = None
vector_search = None

def load_db():
    global vector_search, embeddings
    print("--- [AI] Starting Database Initialization... ---", flush=True)
    
    current_uri = os.getenv("MONGODB_URI")
    if not current_uri:
        print("--- [WARNING] MONGODB_URI is empty! ---", flush=True)
        return

    try:
        print("--- [AI] Connecting to MongoDB Atlas... ---", flush=True)
        db_client = MongoClient(
            current_uri,
            tls=True,
            tlsCAFile=certifi.where(),
            tlsAllowInvalidCertificates=True,
            serverSelectionTimeoutMS=3000 
        )
        db_client.admin.command('ping')

        collection = db_client[DB_NAME][COLLECTION_NAME]
        
        if embeddings is None:
            embeddings = HuggingFaceEmbeddings(
                model_name='sentence-transformers/all-MiniLM-L6-v2', 
                model_kwargs={'device': 'cpu'}
            )
            
        vector_search = MongoDBAtlasVectorSearch(
            collection=collection,
            embedding=embeddings,
            index_name=ATLAS_VECTOR_SEARCH_INDEX_NAME,
            text_key="text" 
        )
        print("--- [SUCCESS] Connected to MongoDB Atlas Vector Search ---", flush=True)
    except Exception as e:
        print(f"--- [ERROR] Database Initialization failed: {e} ---", flush=True)

@app.on_event("startup")
async def startup_event():
    load_db()

# Session storage (Key: CallSid)
sessions = {}
session_state = {} 

def _run_llm(messages, max_tokens=250):
    completion = groq_client.chat.completions.create(
        model="llama-3.1-8b-instant",
        messages=messages,
        max_tokens=max_tokens
    )
    return completion.choices[0].message.content

def extract_intent_and_entities(user_input, current_state):
    """
    Extracts skill, location, intent, and target_job from user speech.
    Returns a dict.
    """
    prompt = (
        "You are an AI that extracts structured data from spoken Hindi/Hinglish.\n"
        "The user is talking to a job search voice assistant.\n"
        f"User said: '{user_input}'\n"
        f"Current state: {json.dumps(current_state)}\n\n"
        "Extract the following fields and return ONLY a valid JSON object. Do not wrap in markdown or add explanation.\n"
        "- intent: 'job_search', 'apply_job', 'check_status', 'more_info', 'yes', 'no', or 'unknown'\n"
        "- skill: The job role or skill they have (e.g. 'driver', 'tailor', 'security'). Null if not mentioned.\n"
        "- location: The city or area they want to work in (e.g. 'Hubli', 'Bangalore'). Null if not mentioned.\n"
        "- target_job: If they refer to a specific job from previous options (e.g., 'doosre wale' -> 'second', 'first one' -> 'first'), extract it here. Null if not mentioned.\n"
        "- experience: Any mentioned experience (e.g. '3 years', 'fresher'). Null if not mentioned.\n"
        "- has_license: Boolean if they mentioned having a driving license. Null if not mentioned.\n"
        "Respond ONLY with valid JSON."
    )
    try:
        completion = groq_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
            max_tokens=200
        )
        res = completion.choices[0].message.content.strip()
        print(f"--- [INTENT EXTRACTOR] Output: {res} ---")
        return json.loads(res)
    except Exception as e:
        print(f"--- [ERROR] Intent extraction failed: {e} ---")
        return {"intent": "unknown", "skill": None, "location": None, "target_job": None, "experience": None, "has_license": None}

def get_relevant_jobs(skill, location):
    if vector_search and skill:
        try:
            query = f"{skill} jobs in {location}" if location else f"{skill} jobs"
            docs = vector_search.similarity_search(query, k=3)
            jobs = [doc.page_content for doc in docs]
            # Fallback for testing if DB is empty
            if not jobs:
                if "driv" in skill.lower():
                    jobs = [
                        "Job 1: Delivery driver with a logistics company in Hubli. Needs 2 years experience.",
                        "Job 2: Personal driver for a family in Hubli. Full-time role. Needs driving license and 1 year experience. Salary 15,000 to 18,000."
                    ]
                else:
                    jobs = [f"Found some generic {skill} jobs in {location or 'your area'}."]
            return jobs
        except Exception as e:
            print(f"--- [ERROR] MongoDB Search failed: {e} ---")
    
    # Dummy fallback if no DB connected
    return [
        "Job 1: Delivery driver with a logistics company in Hubli. Needs 2 years experience.",
        "Job 2: Personal driver for a family in Hubli. Full-time role. Needs driving license and 1 year experience. Salary 15000 to 18000."
    ]

def get_ai_response(call_sid, user_input, phone_number):
    try:
        if call_sid not in sessions:
            sessions[call_sid] = [{"role": "system", "content": REDROB_PROMPT}]

        if call_sid not in session_state:
            session_state[call_sid] = {
                "stage": "intent_gathering",
                "skill": None,
                "location": None,
                "experience": None,
                "has_license": None,
                "last_shown_jobs": [],
                "target_job": None,
                "phone": phone_number
            }

        state = session_state[call_sid]
        
        # 1. Extract Intent
        extracted = extract_intent_and_entities(user_input, state)
        
        # Update State with new entities
        if extracted.get("skill"): state["skill"] = extracted["skill"]
        if extracted.get("location"): state["location"] = extracted["location"]
        if extracted.get("experience"): state["experience"] = extracted["experience"]
        if extracted.get("has_license") is not None: state["has_license"] = extracted["has_license"]
        
        intent = extracted.get("intent")
        target_ref = extracted.get("target_job")

        print(f"--- [STATE] Current Stage: {state['stage']}, Intent: {intent} ---")

        # 2. State Machine Logic
        ai_text = ""
        
        if intent == "job_search" or (state["stage"] == "intent_gathering" and state["skill"]):
            state["stage"] = "job_search_results"
            jobs = get_relevant_jobs(state["skill"], state["location"])
            state["last_shown_jobs"] = jobs
            
            jobs_context = "\n".join(jobs)
            prompt = (
                f"The user wants to find a job. Skill: {state['skill']}, Location: {state['location']}.\n"
                f"Here are the jobs found:\n{jobs_context}\n\n"
                "In polite, natural Hindi, summarize these jobs. E.g. 'Haan, Hubli mein 2 driving jobs hain. Ek delivery driver... Doosra personal driver... Kis bare mein zyada jaanna chahenge?'"
            )
            ai_text = _run_llm(sessions[call_sid] + [{"role": "user", "content": prompt}])
            
        elif intent in ["more_info", "apply_job"] or target_ref:
            state["stage"] = "reviewing_job"
            if target_ref and "second" in target_ref.lower() and len(state["last_shown_jobs"]) >= 2:
                selected_job = state["last_shown_jobs"][1]
                state["target_job"] = "personal driver" # Simplification
            elif len(state["last_shown_jobs"]) > 0:
                selected_job = state["last_shown_jobs"][0]
                state["target_job"] = "delivery driver"
            else:
                selected_job = "No specific job found in memory."
            
            prompt = (
                f"The user wants to know more about or apply to a specific job: {target_ref or 'the job'}.\n"
                f"Job Details: {selected_job}\n\n"
                "In natural Hindi, describe the job details (salary, timing, requirements) and ask if they have the required experience/license, or ask if they want to apply."
            )
            ai_text = _run_llm(sessions[call_sid] + [{"role": "user", "content": prompt}])
            
        elif state["stage"] == "reviewing_job" and (intent == "yes" or "apply" in intent or "kar do" in user_input.lower()):
            state["stage"] = "application_confirmation"
            
            # Write to MongoDB
            application_data = {
                "name": "Candidate",
                "phone": state["phone"],
                "skill": state["skill"],
                "location": state["location"],
                "experience": state["experience"] or user_input,
                "job_applied": state["target_job"],
                "consent": True,
                "timestamp": datetime.now(timezone.utc),
                "call_sid": call_sid
            }
            save_application(application_data)
            
            prompt = (
                "The user just confirmed they want to apply. The application has been saved to the database.\n"
                "In natural Hindi, say: 'Application ho gaya hai. Aapko interview ke liye call aayega agle 2-3 dino mein. Kuch aur madad chahiye?'"
            )
            ai_text = _run_llm(sessions[call_sid] + [{"role": "user", "content": prompt}])
            
        elif intent == "check_status":
            profile = get_candidate_profile(state["phone"])
            if profile:
                job_applied = profile.get("job_applied", "naukri")
                prompt = f"The user asked for application status. They previously applied for '{job_applied}'. Tell them in Hindi that their application is under review and they will be contacted soon."
            else:
                prompt = "The user asked for application status, but we don't have an application for this number. Inform them politely in Hindi."
            ai_text = _run_llm(sessions[call_sid] + [{"role": "user", "content": prompt}])
            
        elif intent == "no" or "nahi" in user_input.lower():
            state["stage"] = "done"
            ai_text = "Dhanyavaad! Phir milte hain. Aapka din shubh ho."
        else:
            prompt = (
                f"The user said: '{user_input}'.\n"
                "Respond naturally in Hindi as Redrob Aawaz to help them with job search or application."
            )
            ai_text = _run_llm(sessions[call_sid] + [{"role": "user", "content": prompt}])

        sessions[call_sid].append({"role": "user", "content": user_input})
        sessions[call_sid].append({"role": "assistant", "content": ai_text})
        
        return ai_text

    except Exception as e:
        print(f"--- [ERROR] AI processing failed for {call_sid}: {e} ---")
        return "Maaf kijiye, mujhe samajh nahi aaya. Kya aap dohra sakte hain?"

def trigger_callback(user_number: str):
    time.sleep(3)
    try:
        print(f"--- [TELEPHONY] Calling back: {user_number} ---")
        client.calls.create(
            to=user_number,
            from_=TWILIO_PHONE_NUMBER,
            url=f"{BASE_URL}/voice-callback",
            status_callback=f"{BASE_URL}/call-status",
            status_callback_event=['completed']
        )
    except Exception as e:
        print(f"--- [ERROR] Callback failed for {user_number}: {e} ---")

@app.api_route("/call-status", methods=["POST"])
async def call_status(background_tasks: BackgroundTasks, CallSid: str = Form(None), CallStatus: str = Form(None), To: str = Form(None), CallDuration: int = Form(None)):
    print(f"--- [CALL STATUS] Call {CallSid} is {CallStatus} to {To} ---")
    if CallStatus in ["completed", "canceled", "failed", "no-answer"]:
        if CallSid in session_state:
            # Analytics or wrap-up can go here
            session_state.pop(CallSid, None)
            sessions.pop(CallSid, None)
    return Response(status_code=200)

@app.api_route("/incoming-call", methods=["GET", "POST"])
async def handle_incoming_call(background_tasks: BackgroundTasks, From: str = Form(None), request: Request = None):
    if not From:
        From = request.query_params.get("From")
    
    if not From:
        return Response(content="<Response><Say>Server live!</Say></Response>", media_type="application/xml")
    
    print(f"--- [INCOMING] Call from: {From} ---")
    background_tasks.add_task(trigger_callback, From)
    
    response = VoiceResponse()
    response.reject(reason="busy")
    return Response(content=str(response), media_type="application/xml")

@app.api_route("/voice-callback", methods=["GET", "POST"])
async def voice_callback(CallSid: str = Form(None), To: str = Form(None), request: Request = None):
    if not CallSid:
        CallSid = request.query_params.get("CallSid", "unknown")
    if not To:
        To = request.query_params.get("To", "unknown")
    
    print(f"--- [CALLBACK] CallSid: {CallSid}, To: {To} ---")
    
    if CallSid not in sessions:
        sessions[CallSid] = [{"role": "system", "content": REDROB_PROMPT}]
    
    # Check if returning user
    profile = get_candidate_profile(To)
    if profile:
        greeting = "Namaste! Aap Redrob Aawaz mein wapas aaye hain. Kya aapko apni application ka status jaanna hai, ya nayi naukri dhoondni hai?"
    else:
        greeting = "Namaste! Aap Redrob Aawaz mein kaise madad chahte hain — naukri dhoondni hai, ya pehle ki application ka status jaanna hai?"
    
    response = VoiceResponse()
    gather = response.gather(
        input="speech", 
        action=f"{BASE_URL}/handle-speech", 
        timeout=10,
        speechTimeout="auto",
        speechModel="phone_call",
        language=LANGUAGE_CODE
    )
    gather.say(greeting, voice=VOICE_NAME, language=LANGUAGE_CODE)
    
    response.redirect(f"{BASE_URL}/voice-callback")
    return Response(content=str(response), media_type="application/xml")

@app.api_route("/handle-speech", methods=["GET", "POST"])
async def handle_speech(CallSid: str = Form(None), SpeechResult: str = Form(None), To: str = Form(None), request: Request = None):
    if not CallSid:
        CallSid = request.query_params.get("CallSid", "unknown")
    if not To:
        To = request.query_params.get("To", "unknown")
    
    user_input = SpeechResult
    try:
        save_message(CallSid, "student", user_input)
    except Exception as e:
        print(f"--- [WARNING] Could not save student message: {e} ---")
        
    print(f"--- [RESPONSE] CallSid: {CallSid}, User said: {user_input} ---")
    response = VoiceResponse()
    
    if user_input and any(bye in user_input.lower() for bye in ["bye", "dhanyavaad", "kaam ho gaya"]):
        response.say("Dhanyavaad! Phir milte hain.", voice=VOICE_NAME, language=LANGUAGE_CODE)
        response.hangup()
        return Response(content=str(response), media_type="application/xml")
    
    if not user_input:
        gather = response.gather(
            input="speech",
            action=f"{BASE_URL}/handle-speech",
            timeout=10,
            speechTimeout="auto",
            speechModel="phone_call",
            language=LANGUAGE_CODE
        )
        gather.say("Maaf kijiye, main sun nahi payi. Kya aap dohra sakte hain?", voice=VOICE_NAME, language=LANGUAGE_CODE)
        response.redirect(f"{BASE_URL}/handle-speech")
        return Response(content=str(response), media_type="application/xml")

    ai_text = get_ai_response(CallSid, user_input, To)
    
    try:
        save_message(CallSid, "agent", ai_text)
    except Exception as e:
        print(f"--- [WARNING] Could not save agent message: {e} ---")

    if "phir milte hain" in ai_text.lower() or "din shubh ho" in ai_text.lower():
        response.say(ai_text, voice=VOICE_NAME, language=LANGUAGE_CODE)
        response.hangup()
        return Response(content=str(response), media_type="application/xml")

    gather = response.gather(
        input="speech",
        action=f"{BASE_URL}/handle-speech",
        timeout=15,
        speechTimeout="auto",
        speechModel="phone_call",
        language=LANGUAGE_CODE
    )
    gather.say(ai_text, voice=VOICE_NAME, language=LANGUAGE_CODE)
    response.redirect(f"{BASE_URL}/handle-speech")
    return Response(content=str(response), media_type="application/xml")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
