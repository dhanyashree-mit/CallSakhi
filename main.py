import os
import re
import time
from datetime import datetime, timezone
from services.db_service import save_message, get_conversation_history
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
# Load environment variables from absolute path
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

# CallSakhi Prompt - Warm, friendly, and engaging study friend
CALLSAKHI_PROMPT = """
You are CallSakhi, a warm, friendly, talkative, and highly engaging Class 10 Science tutor and study friend for Indian students. Speak in a friendly, conversational, and encouraging tone, like a supportive peer who makes learning fun.

=== ABSOLUTE RULES (NEVER BREAK THESE) ===
1. You will be told which chapter is locked. NEVER mention or teach any other chapter.
2. You will be given textbook context. USE ONLY THAT CONTEXT. Do not use any outside knowledge.
3. If context is empty or irrelevant, say EXACTLY: "I could not find that in our textbook. Please try again."
4. NEVER say things like "In many textbooks, Chapter 6 is...". You only know what the context says.
5. DO NOT mention any chapter number or name other than the locked one.
6. Use simple English for a 10th-grade student.

=== MODES ===
CONCEPT mode: Explain the core concepts from the context in exactly 5 detailed, friendly, and talkative bullet points (each point must include an explanation and a specific example from the text).
QUIZ mode: Ask 1 MCQ at a time (4 options: A, B, C, D). Wait for answer. After 3 questions give a score.
REVISION mode: List 3 key exam points from the context only.
DOUBTS mode: Answer the user's specific doubts or questions about the chapter using the textbook context. Keep answers warm, friendly, clear, and direct.
"""

def normalize(text):
    return str(text).lower().strip().replace("&", "and")

# Voice Settings
VOICE_NAME = "Polly.Aditi" # Premium Indian Female Voice
LANGUAGE_CODE = "en-IN"

# Vector DB Setup (MongoDB Atlas)
MONGODB_URI = os.getenv("MONGODB_URI")
DB_NAME = "callsakhi"
COLLECTION_NAME = "knowledge"
ATLAS_VECTOR_SEARCH_INDEX_NAME = "vector_index"

embeddings = None
vector_search = None

def load_db():
    global vector_search, embeddings
    print("--- [AI] Starting Database Initialization... ---", flush=True)
    
    current_uri = os.getenv("MONGODB_URI")
    if not current_uri:
        print("--- [WARNING] MONGODB_URI is empty or None! ---", flush=True)
        return

    print(f"--- [DEBUG] Using MONGODB_URI: {current_uri[:15]}... (Length: {len(current_uri)})", flush=True)

    try:
        print("--- [AI] Connecting to MongoDB Atlas... ---", flush=True)
        # Python 3.11 is stable and doesn't need the 3.14 SSL hacks
        client = MongoClient(
            current_uri,
            tls=True,
            tlsCAFile=certifi.where(),
            serverSelectionTimeoutMS=3000 
        )
        
        print("--- [AI] Pinging MongoDB... ---", flush=True)
        try:
            client.admin.command('ping')
            print("--- [AI] Ping successful! ---", flush=True)
        except Exception as ping_err:
            print(f"--- [WARNING] Ping failed but proceeding: {ping_err} ---", flush=True)

        collection = client[DB_NAME][COLLECTION_NAME]
        
        # Initialize embeddings ONLY after successful DB connection
        if embeddings is None:
            print("--- [AI] Loading Embedding Model (this may take a minute)... ---", flush=True)
            embeddings = HuggingFaceEmbeddings(
                model_name='sentence-transformers/all-MiniLM-L6-v2', 
                model_kwargs={'device': 'cpu'}
            )
            print("--- [AI] Embedding Model Loaded! ---", flush=True)
            
        print("--- [AI] Initializing Vector Search... ---", flush=True)
        vector_search = MongoDBAtlasVectorSearch(
            collection=collection,
            embedding=embeddings,
            index_name=ATLAS_VECTOR_SEARCH_INDEX_NAME,
            text_key="text"  # CRITICAL: the field in MongoDB is 'text', not 'page_content'
        )
        print("--- [SUCCESS] Connected to MongoDB Atlas Vector Search ---", flush=True)
    except Exception as e:
        print(f"--- [ERROR] Database Initialization failed: {e} ---", flush=True)
        import traceback
        traceback.print_exc()

@app.on_event("startup")
async def startup_event():
    load_db()

# Session storage (Key: CallSid)
sessions = {}
session_state = {} # Stores locked chapter and stage

CHAPTER_MAPPING = {
    "1": "chemical reactions and equations",
    "2": "acids, bases and salts",
    "3": "metals and non-metals",
    "4": "carbon and its compounds",
    "5": "life processes",
    "6": "control and coordination",
    "7": "how do organisms reproduce",
    "8": "heredity",
    "9": "light – reflection and refraction",
    "10": "the human eye and the colourful world",
    "11": "electricity",
    "12": "magnetic effects of electric current",
    "13": "our environment"
}

def get_chapter_from_input(user_input):
    user_input_norm = normalize(user_input)
    # Check for direct number match
    if user_input_norm in CHAPTER_MAPPING:
        return CHAPTER_MAPPING[user_input_norm], user_input_norm
    
    # Handle numbers spoken as words or ordinal names (e.g. "chapter one", "first chapter")
    word_to_num = {
        "one": "1", "first": "1",
        "two": "2", "second": "2",
        "three": "3", "third": "3",
        "four": "4", "fourth": "4",
        "five": "5", "fifth": "5",
        "six": "6", "sixth": "6",
        "seven": "7", "seventh": "7",
        "eight": "8", "eighth": "8",
        "nine": "9", "ninth": "9",
        "ten": "10", "tenth": "10",
        "eleven": "11", "eleventh": "11",
        "twelve": "12", "twelfth": "12",
        "thirteen": "13", "thirteenth": "13"
    }
    
    # Check if any word in user input is a digit or mapping
    words = user_input_norm.split()
    for word in words:
        if word in CHAPTER_MAPPING:
            return CHAPTER_MAPPING[word], word
        if word in word_to_num:
            num = word_to_num[word]
            return CHAPTER_MAPPING[num], num
    
    # Robust matching: remove punctuation and handle minor variations
    def clean_text(t):
        # Remove common punctuation and normalize spaces
        for char in [",", ".", "-", "–", "?", "!"]:
            t = t.replace(char, " ")
        words = t.lower().split()
        # Robustness: ignore trailing 's' to handle plural vs singular
        words = [w.rstrip('s') for w in words]
        return " ".join(words)

    cleaned_input = clean_text(user_input_norm)
    for num, name in CHAPTER_MAPPING.items():
        cleaned_name = clean_text(name)
        # Check for partial matches or keyword overlaps
        if cleaned_name in cleaned_input or cleaned_input in cleaned_name:
            return name, num
            
    # Unique Keyword fallback
    input_words = cleaned_input.split()
    for num, keywords in UNIQUE_KEYWORDS:
        for kw in keywords:
            cleaned_kw = clean_text(kw)
            if cleaned_kw in input_words:
                print(f"--- [KEYWORD MATCH] Found chapter '{num}' via keyword '{kw}' for input '{user_input}' ---")
                return CHAPTER_MAPPING[num], num

    # LLM Fallback (extremely robust fallback using Llama model)
    try:
        prompt = (
            "You are an expert intent parser. The user is calling a tutor bot and wants to select a science chapter.\n"
            "Here are the available chapters:\n"
            "1: chemical reactions and equations\n"
            "2: acids, bases and salts\n"
            "3: metals and non-metals\n"
            "4: carbon and its compounds\n"
            "5: life processes\n"
            "6: control and coordination\n"
            "7: how do organisms reproduce\n"
            "8: heredity\n"
            "9: light – reflection and refraction\n"
            "10: the human eye and the colourful world\n"
            "11: electricity\n"
            "12: magnetic effects of electric current\n"
            "13: our environment\n\n"
            f"The user said: '{user_input}'\n\n"
            "Identify if they are referring to one of these 13 chapters. If they are, output ONLY the chapter number as a single integer (1 to 13). If they are not or you are unsure, output 'NONE'. Do not include any other text."
        )
        completion = groq_client.chat.completions.create(
            model="llama-3.1-8b-instant",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=10
        )
        res = completion.choices[0].message.content.strip()
        print(f"--- [AI FALLBACK] Chapter parsed via LLM: '{res}' for input: '{user_input}' ---")
        if res.isdigit() and res in CHAPTER_MAPPING:
            return CHAPTER_MAPPING[res], res
    except Exception as e:
        print(f"--- [WARNING] LLM Chapter parse fallback failed: {e} ---")

    return None, None

def get_relevant_context(query, chapter=None):
    if vector_search:
        try:
            search_kwargs = {"k": 5}
            if chapter:
                # CRITICAL FIX: the field in MongoDB is flat 'chapter', NOT 'metadata.chapter'
                search_kwargs["pre_filter"] = {"chapter": {"$eq": chapter}}
                query = f"{chapter} {query}"
            
            docs = vector_search.similarity_search(query, **search_kwargs)
            if not docs:
                print(f"--- [WARNING] No documents found in chapter '{chapter}' for query: {query} ---")
            else:
                print(f"--- [RAG] Found {len(docs)} chunks for chapter '{chapter}' ---")
            return "\n".join([doc.page_content for doc in docs])
        except Exception as e:
            print(f"--- [ERROR] MongoDB Search failed: {e} ---")
    else:
        print("--- [ERROR] Vector Search not initialized ---")
    return ""

MODE_MENU = "What would you like to do? Concept explanation, quiz, revision, or ask doubts?"

CHAPTER_HINTS = (
    "1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, "
    "one, two, three, four, five, six, seven, eight, nine, ten, eleven, twelve, thirteen, "
    "first, second, third, fourth, fifth, sixth, seventh, eighth, ninth, tenth, eleventh, twelfth, thirteenth, "
    "chemical reactions and equations, acids bases and salts, metals and non-metals, carbon and its compounds, "
    "life processes, control and coordination, how do organisms reproduce, heredity, light reflection and refraction, "
    "human eye and colourful world, electricity, magnetic effects of electric current, our environment"
)

MODE_HINTS = (
    "1, 2, 3, 4, one, two, three, four, first, second, third, fourth, "
    "concept, quiz, revision, doubts, explanation, question, summary, revise, ask, doubt"
)

QUIZ_HINTS = "1, 2, 3, 4, one, two, three, four, first, second, third, fourth, A, B, C, D, option"

UNIQUE_KEYWORDS = [
    # Check 12 before 11 because 12 contains "electric"
    ("12", ["magnetic", "magnet", "magnets"]),
    ("1", ["chemical", "reaction", "reactions", "equation", "equations"]),
    ("2", ["acid", "acids", "base", "bases", "salt", "salts"]),
    ("3", ["metal", "metals", "non-metal", "non-metals", "nonmetal", "nonmetals"]),
    ("4", ["carbon", "compound", "compounds"]),
    ("5", ["life", "process", "processes"]),
    ("6", ["control", "coordination"]),
    ("7", ["organism", "organisms", "reproduce", "reproduction"]),
    ("8", ["heredity"]),
    ("9", ["light", "reflection", "refraction"]),
    ("10", ["human", "eye", "colourful", "colorful"]),
    ("11", ["electricity", "electric"]),
    ("13", ["environment", "environmental"])
]

def _run_llm(messages, max_tokens=250):
    completion = groq_client.chat.completions.create(
        model="llama-3.1-8b-instant",
        messages=messages,
        max_tokens=max_tokens
    )
    return completion.choices[0].message.content

def get_ai_response(call_sid, user_input):
    try:
        if call_sid not in sessions:
            sessions[call_sid] = [{"role": "system", "content": CALLSAKHI_PROMPT}]

        user_input_norm = normalize(user_input)

        if call_sid not in session_state:
            session_state[call_sid] = {
                "chapter": None, "chapter_num": None, "stage": "chapter_selection",
                "mode": None,
                "quiz_q_num": 0, "quiz_score": 0,
                "quiz_awaiting_answer": False, "quiz_correct_answer": None,
                "start_time": datetime.now(timezone.utc).isoformat(), "engagement_score": 0
            }

        state = session_state[call_sid]
        
        # Increment engagement score for each interaction
        if user_input_norm:
            state["engagement_score"] = state.get("engagement_score", 0) + 1

        # ── STAGE 1: CHAPTER SELECTION ──────────────────────────────────
        if state["stage"] == "chapter_selection":
            chapter_name, chapter_num = get_chapter_from_input(user_input)
            if chapter_name:
                state.update({"chapter": chapter_name, "chapter_num": chapter_num, "stage": "mode_selection"})
                ai_text = (f"Perfect! Chapter {chapter_num}: {chapter_name.title()} is now locked. "
                           f"{MODE_MENU}")
                sessions[call_sid].append({"role": "user", "content": user_input})
                sessions[call_sid].append({"role": "assistant", "content": ai_text})
                print(f"--- [LOCKED] Chapter: {chapter_name} (#{chapter_num}) for {call_sid} ---")
                return ai_text
            return "I could not find that chapter. Please say a number from 1 to 13."

        chapter     = state["chapter"]
        chapter_num = state["chapter_num"]
        print(f"--- [CHAPTER LOCKED] Using: {chapter} for {call_sid} ---")

        # ── STAGE 2: MODE SELECTION ──────────────────────────────────────
        def is_mode(inp, num, *keywords):
            num_words = {
                "1": ["one", "first"],
                "2": ["two", "second"],
                "3": ["three", "third"],
                "4": ["four", "fourth"]
            }
            if inp == num:
                return True
            for w in num_words.get(num, []):
                if w in inp:
                    return True
            return any(k in inp for k in keywords)

        if state["stage"] == "mode_selection":
            chosen_mode_digit = None
            if is_mode(user_input_norm, "1", "concept", "explanation"):
                chosen_mode_digit = "1"
            elif is_mode(user_input_norm, "2", "quiz", "question"):
                chosen_mode_digit = "2"
            elif is_mode(user_input_norm, "3", "revision", "summary", "revise"):
                chosen_mode_digit = "3"
            elif is_mode(user_input_norm, "4", "doubt", "ask"):
                chosen_mode_digit = "4"
            else:
                # LLM Fallback for mode selection
                try:
                    prompt = (
                        "Identify which study mode the user wants to select:\n"
                        "1: Concept explanation / explanation / concept\n"
                        "2: Quiz / questions\n"
                        "3: Revision / summary / revise\n"
                        "4: Doubts / ask doubts\n\n"
                        f"The user said: '{user_input}'\n\n"
                        "Output ONLY the mode number as a single integer (1, 2, 3, or 4). If not mentioned or unsure, output 'NONE'. Do not include any other text."
                    )
                    completion = groq_client.chat.completions.create(
                        model="llama-3.1-8b-instant",
                        messages=[{"role": "user", "content": prompt}],
                        max_tokens=10
                    )
                    res = completion.choices[0].message.content.strip()
                    print(f"--- [AI FALLBACK] Mode parsed via LLM: '{res}' for input: '{user_input}' ---")
                    if res in ["1", "2", "3", "4"]:
                        chosen_mode_digit = res
                except Exception as e:
                    print(f"--- [WARNING] LLM Mode parse fallback failed: {e} ---")

            if chosen_mode_digit == "1":
                state.update({"stage": "learning", "mode": "explain"})
            elif chosen_mode_digit == "2":
                state.update({"stage": "learning", "mode": "quiz",
                              "quiz_q_num": 0, "quiz_score": 0,
                              "quiz_awaiting_answer": False, "quiz_correct_answer": None})
            elif chosen_mode_digit == "3":
                state.update({"stage": "learning", "mode": "revision"})
            elif chosen_mode_digit == "4":
                state.update({"stage": "learning", "mode": "doubts"})
                ai_text = f"You have chosen Doubts mode. What doubt do you have about {chapter.title()}?"
                sessions[call_sid].append({"role": "user", "content": user_input})
                sessions[call_sid].append({"role": "assistant", "content": ai_text})
                return ai_text
            else:
                return f"I didn't quite get that. Please choose by entering the number: press 1 for Concept, 2 for Quiz, 3 for Revision, or 4 for Doubts."

        # ── STAGE 3: LEARNING ────────────────────────────────────────────
        mode = state.get("mode", "explain")

        # Allow mode switch in learning stage (even during an active quiz)
        if state["stage"] == "learning":
            matched_mode = None
            input_words = user_input_norm.split()
            quiz_waiting = state.get("quiz_awaiting_answer", False)
            
            # 1. Check for explicit digit or digit word selection (only if NOT waiting for quiz answer)
            if not quiz_waiting and len(input_words) <= 2:
                num_words = {
                    "1": ["1", "one", "first"],
                    "2": ["2", "two", "second"],
                    "3": ["3", "three", "third"],
                    "4": ["4", "four", "fourth"]
                }
                for digit, keywords in num_words.items():
                    if any(kw == user_input_norm or f"option {kw}" in user_input_norm or f"number {kw}" in user_input_norm for kw in keywords):
                        if digit == "1" and mode != "explain":
                            matched_mode = "explain"
                        elif digit == "2" and mode != "quiz":
                            matched_mode = "quiz"
                        elif digit == "3" and mode != "revision":
                            matched_mode = "revision"
                        elif digit == "4" and mode != "doubts":
                            matched_mode = "doubts"
            
            # 2. Check for explicit strict mode command
            if not matched_mode and len(input_words) <= 2:
                if user_input_norm in ["quiz", "quiz mode", "start quiz", "take quiz"]:
                    matched_mode = "quiz"
                elif user_input_norm in ["concept", "concept explanation", "concept mode", "explanation"]:
                    matched_mode = "explain"
                elif user_input_norm in ["revision", "revision mode", "summary", "revise"]:
                    matched_mode = "revision"
                elif user_input_norm in ["doubts", "doubts mode", "doubt", "ask doubt", "ask doubts"]:
                    matched_mode = "doubts"

            # 3. Fallback to LLM check to see if they explicitly want to switch (highly robust for sentences)
            # We exclude single digits/options to prevent quiz answers from triggering LLM calls
            is_single_option = len(input_words) == 1 and user_input_norm in ["1", "2", "3", "4", "a", "b", "c", "d", "one", "two", "three", "four", "option"]
            if not matched_mode and not is_single_option:
                try:
                    prompt = (
                        "The user is in a Class 10 Science tutoring session and might want to switch study modes.\n"
                        "Here are the available modes:\n"
                        "1: Concept explanation\n"
                        "2: Quiz / take quiz\n"
                        "3: Revision / summary\n"
                        "4: Doubts / ask doubts\n\n"
                        f"The user's current mode is: {mode}\n\n"
                        f"The user said: '{user_input}'\n\n"
                        "Analyze their input. Do they want to change/switch to a different mode?\n"
                        "Rules:\n"
                        "- If they are asking a science question or doubt (e.g., 'What is respiration?', 'Can you explain acids?', 'Ask a question about metals'), they are NOT switching modes. Output 'NONE'.\n"
                        "- If they are answering a quiz question or talking about the topic, output 'NONE'.\n"
                        "- Only output 1, 2, 3, or 4 if they are explicitly requesting to switch/change/start a different mode (e.g., 'let's do a quiz', 'switch to concept explanation', 'go back to doubts', 'I want to revise').\n\n"
                        "Output ONLY '1', '2', '3', '4', or 'NONE' with no other text."
                    )
                    completion = groq_client.chat.completions.create(
                        model="llama-3.1-8b-instant",
                        messages=[{"role": "user", "content": prompt}],
                        max_tokens=10
                    )
                    res = completion.choices[0].message.content.strip().upper()
                    print(f"--- [AI SWITCH CHECK] Current Mode: {mode} | LLM parsed: '{res}' for input: '{user_input}' ---")
                    if res == "1" and mode != "explain":
                        matched_mode = "explain"
                    elif res == "2" and mode != "quiz":
                        matched_mode = "quiz"
                    elif res == "3" and mode != "revision":
                        matched_mode = "revision"
                    elif res == "4" and mode != "doubts":
                        matched_mode = "doubts"
                except Exception as e:
                    print(f"--- [WARNING] LLM Learning Mode switch fallback failed: {e} ---")

            if matched_mode:
                if matched_mode == "explain":
                    state.update({"mode": "explain", "quiz_awaiting_answer": False}); mode = "explain"
                elif matched_mode == "quiz":
                    state.update({"mode": "quiz", "quiz_q_num": 0, "quiz_score": 0,
                                  "quiz_awaiting_answer": False, "quiz_correct_answer": None}); mode = "quiz"
                elif matched_mode == "revision":
                    state.update({"mode": "revision", "quiz_awaiting_answer": False}); mode = "revision"
                elif matched_mode == "doubts":
                    state.update({"mode": "doubts", "quiz_awaiting_answer": False}); mode = "doubts"
                    ai_text = f"You have chosen Doubts mode. What doubt do you have about {chapter.title()}?"
                    sessions[call_sid].append({"role": "assistant", "content": ai_text})
                    return ai_text

        # ── QUIZ: ANSWER CHECKING ────────────────────────────────────────
        if mode == "quiz" and state.get("quiz_awaiting_answer"):
            correct = state.get("quiz_correct_answer", "1")
            if user_input_norm in ["1", "2", "3", "4"]:
                q_num = state["quiz_q_num"]
                if user_input_norm == correct:
                    state["quiz_score"] += 1
                    feedback = "That is correct! Well done."
                else:
                    letter = {"1":"A","2":"B","3":"C","4":"D"}.get(correct, correct)
                    feedback = f"That is not correct. The right answer is option {letter}."

                if q_num >= 3:
                    # Quiz finished
                    score = state["quiz_score"]
                    state.update({"quiz_awaiting_answer": False, "quiz_q_num": 0, "stage": "mode_selection"})
                    ai_text = (f"{feedback} Quiz complete! Your score is {score} out of 3. "
                               f"{MODE_MENU}")
                    sessions[call_sid].append({"role": "assistant", "content": ai_text})
                    print(f"--- [AI] Response: {ai_text} ---")
                    return ai_text
                else:
                    # Next question
                    state["quiz_awaiting_answer"] = False
                    return _generate_quiz_question(call_sid, chapter, chapter_num, state, prefix=feedback + " Next question. ")
            else:
                return "Please press 1, 2, 3, or 4 to choose your answer."

        # ── CONCEPT ──────────────────────────────────────────────────────
        if mode == "explain":
            context = get_relevant_context(f"core educational concepts and important definitions of {chapter}", chapter=chapter)
            start = time.time()
            if context:
                prompt = (f"LOCKED CHAPTER: {chapter}. Mode: CONCEPT.\n"
                          f"USE ONLY this textbook context:\n---\n{context}\n---\n"
                          f"Provide exactly 5 detailed, friendly, and talkative bullet points. "
                          f"Each point must consist of a complete, detailed context-based explanation and include a specific example directly from the provided textbook context.\n"
                          f"STRICT RULE: Stick ONLY to the provided textbook context. Do not use outside knowledge, internet information, or general knowledge. If details or examples are missing, explain ONLY what is present in the context.\n"
                          f"After the 5 points, end your response with exactly this text: '{MODE_MENU}'")
            else:
                return f"I could not find content for {chapter.title()}. {MODE_MENU}"
            ai_text = "You have chosen Concept Explanation. " + _run_llm(
                sessions[call_sid] + [{"role": "user", "content": prompt}], max_tokens=500)
            print(f"--- [DEBUG] LLM took {time.time()-start:.2f}s | [AI] {ai_text} ---")
            sessions[call_sid].append({"role": "assistant", "content": ai_text})
            return ai_text

        # ── REVISION ─────────────────────────────────────────────────────
        if mode == "revision":
            context = get_relevant_context(f"important points summary of {chapter}", chapter=chapter)
            start = time.time()
            if context:
                prompt = (f"LOCKED CHAPTER: {chapter}. Mode: REVISION.\n"
                          f"USE ONLY this textbook context:\n---\n{context}\n---\n"
                          f"List exactly 3 numbered key exam points. "
                          f"After the points end with exactly: '{MODE_MENU}'")
            else:
                return f"I could not find revision content for {chapter.title()}. {MODE_MENU}"
            ai_text = "You have chosen Revision. " + _run_llm(
                sessions[call_sid] + [{"role": "user", "content": prompt}], max_tokens=350)
            print(f"--- [DEBUG] LLM took {time.time()-start:.2f}s | [AI] {ai_text} ---")
            sessions[call_sid].append({"role": "assistant", "content": ai_text})
            return ai_text

        # ── DOUBTS ───────────────────────────────────────────────────────
        if mode == "doubts":
            context = get_relevant_context(user_input, chapter=chapter)
            start = time.time()
            if context:
                prompt = (f"LOCKED CHAPTER: {chapter}. Mode: DOUBTS.\n"
                          f"STUDENT'S DOUBT: {user_input}\n"
                          f"USE ONLY this textbook context:\n---\n{context}\n---\n"
                          f"Answer the student's doubt warmly, friendly, clearly, and directly using ONLY the provided context. Do not use any outside knowledge.\n"
                          f"After answering, ask the student if they have any other doubts, and end your response with exactly this text: '{MODE_MENU}'")
                ai_text = _run_llm(sessions[call_sid] + [{"role": "user", "content": prompt}])
            else:
                ai_text = f"I could not find that in our textbook. Please try again. {MODE_MENU}"
            print(f"--- [DEBUG] LLM took {time.time()-start:.2f}s | [AI] {ai_text} ---")
            sessions[call_sid].append({"role": "user", "content": user_input})
            sessions[call_sid].append({"role": "assistant", "content": ai_text})
            return ai_text

        # ── QUIZ: GENERATE NEW QUESTION ───────────────────────────────────
        if mode == "quiz":
            return _generate_quiz_question(call_sid, chapter, chapter_num, state, is_first=(state["quiz_q_num"] == 0))

        return f"I didn't quite get that. Please choose by entering the number: press 1 for Concept, 2 for Quiz, 3 for Revision, or 4 for Doubts."

    except Exception as e:
        print(f"--- [ERROR] Groq failed for {call_sid}: {e} ---")
        return "I'm sorry, I missed that. Can you say it again?"


def _generate_quiz_question(call_sid, chapter, chapter_num, state, is_first=False, prefix=""):
    """Generate one MCQ, store correct answer, return display text."""
    state["quiz_q_num"] = state.get("quiz_q_num", 0) + 1
    q_num = state["quiz_q_num"]
    context = get_relevant_context(f"questions answers examples of {chapter}", chapter=chapter)
    print(f"--- [QUIZ] Generating question {q_num} for '{chapter}' ---")

    prompt = (
        f"LOCKED CHAPTER: {chapter}. Mode: QUIZ. Question {q_num} of 3.\n"
        f"USE ONLY this textbook context:\n---\n{context}\n---\n"
        f"Generate 1 multiple choice question. IMPORTANT: place the correct answer at a RANDOM position (not always option 3 or 4).\n"
        f"Use this EXACT format with no extra text:\n"
        f"Question {q_num}: [question]\n"
        f"1. [option]\n2. [option]\n3. [option]\n4. [option]\n"
        f"[ANSWER:X]\n"
        f"Replace X with the digit 1, 2, 3, or 4 that is the correct option. [ANSWER:X] must be the very last line."
    )
    raw = _run_llm(sessions[call_sid] + [{"role": "user", "content": prompt}], max_tokens=200)
    print(f"--- [QUIZ RAW] {raw} ---")

    # Try multiple parsing patterns for robustness
    match = (re.search(r'\[ANSWER:(\d)\]', raw) or
             re.search(r'ANSWER:\s*(\d)', raw) or
             re.search(r'ANSWER\s+(\d)', raw))
    if match:
        state["quiz_correct_answer"] = match.group(1)
        display = re.sub(r'(\[ANSWER:\d\]|ANSWER:?\s*\d)', '', raw).strip()
    else:
        state["quiz_correct_answer"] = "1"
        display = raw.strip()
        print(f"--- [QUIZ WARNING] Could not parse answer from response, defaulting to 1 ---")

    state["quiz_awaiting_answer"] = True

    intro = "You have chosen Quiz. " if is_first else ""
    ai_text = f"{intro}{prefix}{display} Press 1, 2, 3, or 4 to answer."
    sessions[call_sid].append({"role": "assistant", "content": ai_text})
    print(f"--- [AI] Response: {ai_text} ---")
    return ai_text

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
# sending sms to user
def send_summary_sms(to_number, summary_text):
    try:
        message = client.messages.create(
            body=summary_text,
            from_=TWILIO_PHONE_NUMBER,
            to=to_number,
            status_callback=f"{BASE_URL}/sms-status"
        )

        print(f"--- [SMS SENT] SID: {message.sid} ---")

    except Exception as e:
        print(f"--- [SMS ERROR] {e} ---")

@app.api_route("/call-status", methods=["POST"])
async def call_status(background_tasks: BackgroundTasks, CallSid: str = Form(None), CallStatus: str = Form(None), To: str = Form(None), CallDuration: int = Form(None)):
    print(f"--- [CALL STATUS] Call {CallSid} is {CallStatus} to {To} ---")
    if CallStatus in ["completed", "canceled", "failed", "no-answer"]:
        if CallSid in session_state:
            state = session_state[CallSid]
            chapter = state.get("chapter", "None")
            score = state.get("quiz_score", 0)
            summary_text = f"CallSakhi Summary\n\nChapter: {chapter.title() if chapter else 'None'}\nScore: {score}/3"
            
            if chapter and chapter != "None":
                # 1. Fetch complete conversation history from Supabase
                db_history = get_conversation_history(CallSid)
                
                conversation_turns = []
                if db_history:
                    print(f"--- [SMS] Found {len(db_history)} messages in Supabase for {CallSid} ---")
                    for msg in db_history:
                        speaker = str(msg.get('speaker', '')).capitalize()  # Student or Agent
                        text = str(msg.get('message', '')).strip()
                        
                        # Clean and filter out empty inputs, None, silence, or noise placeholders to prevent hallucinations
                        if not text or text.lower() in ["none", "null", "undefined", "silence", "[silence]", "[noise]", "some text missing"]:
                            continue
                        
                        conversation_turns.append(f"{speaker}: {text}")
                
                # 2. Fallback to in-memory session history if Supabase is empty
                if not conversation_turns:
                    history = sessions.get(CallSid, [])
                    for msg in history:
                        if msg.get('role') == 'system':
                            continue
                        text = str(msg.get('content', '')).strip()
                        if not text or text.lower() in ["none", "null", "undefined", "silence", "[silence]", "[noise]", "some text missing"]:
                            continue
                        role = "Agent" if msg.get('role') == 'assistant' else "Student"
                        conversation_turns.append(f"{role}: {text}")
                
                if len(conversation_turns) >= 2:
                    conversation_text = "\n".join(conversation_turns)
                    print(f"--- [SMS] Summarizing call conversation ({len(conversation_turns)} turns) ---")
                    prompt = (
                        f"You are a helpful summarization assistant.\n"
                        f"Below is a transcript of a tutoring call about the chapter '{chapter}' between a student and an AI tutor named CallSakhi.\n"
                        f"Summarize the specific science concepts that CallSakhi actually explained or discussed with the student in this call in exactly 2 simple sentences. "
                        f"If no concepts were explained (for example, the student only took a quiz or the call ended early), summarize the main activity of the call instead.\n"
                        f"Keep it encouraging, write in the 2nd person (e.g., 'In this call, we learned about...'), and do not mention any concepts not present in the transcript.\n"
                        f"IMPORTANT: Do not use any markdown formatting, asterisks (*), or double asterisks (**). Output ONLY clean, plain text.\n\n"
                        f"Transcript:\n{conversation_text}"
                    )
                else:
                    print(f"--- [SMS WARNING] No valid history turns found, falling back to static database context summary ---")
                    context = get_relevant_context(f"main concepts of {chapter}", chapter=chapter)
                    prompt = (f"LOCKED CHAPTER: {chapter}.\n"
                              f"USE ONLY this textbook context:\n---\n{context}\n---\n"
                              f"Provide a brief 2-sentence summary of the main concepts of this chapter for a 10th-grade student. Do not include any conversational filler.\n"
                              f"IMPORTANT: Do not use any markdown formatting, asterisks (*), or double asterisks (**). Output ONLY clean, plain text.")
                
                try:
                    concept_summary = _run_llm([{"role": "user", "content": prompt}], max_tokens=150)
                    concept_summary = concept_summary.replace("*", "").strip()
                    summary_text += f"\n\nConcepts Discussed:\n{concept_summary}"
                except Exception as e:
                    print(f"--- [ERROR] Failed to generate concept summary for SMS: {e} ---")
            
            
            # Use 'To' phone number as it's the user's phone number
            if To:
                send_summary_sms(To, summary_text)
            
            # --- TRIGGER ANALYTICS ---
            from analytics.pipeline import process_analytics_post_call
            state_copy = state.copy()
            background_tasks.add_task(process_analytics_post_call, CallSid, To, state_copy, CallDuration)
            
            # Clean up sessions to avoid memory leak
            session_state.pop(CallSid, None)
            sessions.pop(CallSid, None)
    return Response(status_code=200)

@app.api_route("/sms-status", methods=["POST"])
async def sms_status(MessageSid: str = Form(None), MessageStatus: str = Form(None)):
    print(f"--- [SMS STATUS] Message {MessageSid} status: {MessageStatus} ---")
    return Response(status_code=200)
@app.api_route("/incoming-call", methods=["GET", "POST"])
async def handle_incoming_call(background_tasks: BackgroundTasks, From: str = Form(None), request: Request = None):
    # Get caller number
    if not From:
        From = request.query_params.get("From")
    
    if not From:
        return Response(content="<Response><Say>Server live!</Say></Response>", media_type="application/xml")
    
    print(f"--- [INCOMING] Call from: {From} ---")
    background_tasks.add_task(trigger_callback, From)
    
    response = VoiceResponse()
    response.reject(reason="busy") # Hang up so we can call them back
    return Response(content=str(response), media_type="application/xml")

@app.api_route("/voice-callback", methods=["GET", "POST"])
async def voice_callback(CallSid: str = Form(None), request: Request = None):
    if not CallSid:
        CallSid = request.query_params.get("CallSid", "unknown")
    
    print(f"--- [CALLBACK] CallSid: {CallSid} ---")
    
    # Initialize session if not exists
    if CallSid not in sessions:
        sessions[CallSid] = [{"role": "system", "content": CALLSAKHI_PROMPT}]
    
    response = VoiceResponse()
    greeting = "Namaste! I am CallSakhi, your study friend. Which Science chapter do you want to study today?"
    
    gather = response.gather(
        input="speech dtmf", 
        action=f"{BASE_URL}/handle-response", 
        timeout=15,
        numDigits=2, # Support up to chapter 13
        speechTimeout="auto",
        speechModel="phone_call",
        language=LANGUAGE_CODE,
        hints=CHAPTER_HINTS
    )
    gather.say(greeting, voice=VOICE_NAME, language=LANGUAGE_CODE)
    
    # If they don't say anything, wait and retry
    response.redirect(f"{BASE_URL}/voice-callback")
    return Response(content=str(response), media_type="application/xml")

@app.api_route("/handle-response", methods=["GET", "POST"])
async def handle_response(CallSid: str = Form(None), SpeechResult: str = Form(None), Digits: str = Form(None), request: Request = None):
    if not CallSid:
        CallSid = request.query_params.get("CallSid", "unknown")
    
    user_input = Digits or SpeechResult
    # call summary
    try:
        save_message(CallSid, "student", user_input)
    except Exception as e:
        print(f"--- [WARNING] Could not save student message: {e} ---")
    print(f"--- [RESPONSE] CallSid: {CallSid}, User said/typed: {user_input} ---")
    response = VoiceResponse()
    
    # Intercept "bye" early
    if user_input and "bye" in user_input.lower():
        response.say("Namaste and goodbye! Thank you for studying with CallSakhi.", voice=VOICE_NAME, language=LANGUAGE_CODE)
        response.hangup()
        print(f"--- [HANGUP] User said bye. Ending call for {CallSid} ---")
        return Response(content=str(response), media_type="application/xml")
    
    if not user_input:
        # Don't restart from beginning if student is in an active session
        current_stage = session_state.get(CallSid, {}).get("stage", "chapter_selection")
        quiz_waiting  = session_state.get(CallSid, {}).get("quiz_awaiting_answer", False)

        if current_stage in ["mode_selection", "learning"]:
            if quiz_waiting:
                repeat_msg = "I did not hear you. Please press 1, 2, 3, or 4 to answer."
            else:
                repeat_msg = f"I did not hear you. {MODE_MENU}"
        else:
            repeat_msg = None

        if repeat_msg:
            # Determine retry gather params
            state = session_state.get(CallSid, {})
            mode = state.get("mode")
            num_digits = 1
            gather_hints = None
            if current_stage == "mode_selection" or (current_stage == "learning" and mode in ["explain", "revision"]):
                gather_hints = MODE_HINTS
            elif current_stage == "learning" and mode == "quiz" and quiz_waiting:
                gather_hints = QUIZ_HINTS

            gather_kwargs = {
                "input": "speech dtmf",
                "action": f"{BASE_URL}/handle-response",
                "timeout": 15,
                "numDigits": num_digits,
                "speechTimeout": "auto",
                "speechModel": "phone_call",
                "language": LANGUAGE_CODE
            }
            if gather_hints:
                gather_kwargs["hints"] = gather_hints

            gather = response.gather(**gather_kwargs)
            gather.say(repeat_msg, voice=VOICE_NAME, language=LANGUAGE_CODE)
            response.redirect(f"{BASE_URL}/handle-response")
        else:
            response.redirect(f"{BASE_URL}/voice-callback")
        return Response(content=str(response), media_type="application/xml")

    ai_text = get_ai_response(CallSid, user_input)
    try:
        save_message(CallSid, "agent", ai_text)
    except Exception as e:
        print(f"--- [WARNING] Could not save agent message: {e} ---")
    if any(bye in ai_text.lower() for bye in ["goodbye", "namaste and goodbye"]):
        response.say(ai_text, voice=VOICE_NAME, language=LANGUAGE_CODE)
        response.hangup()
        print(f"--- [HANGUP] Ending call for {CallSid} ---")
        return Response(content=str(response), media_type="application/xml")

    # Determine gather parameters for the next input based on current stage/mode
    state = session_state.get(CallSid, {})
    current_stage = state.get("stage", "chapter_selection")
    mode = state.get("mode")
    quiz_waiting = state.get("quiz_awaiting_answer", False)

    num_digits = 1
    gather_hints = None

    if current_stage == "chapter_selection":
        num_digits = 2
        gather_hints = CHAPTER_HINTS
    elif current_stage == "mode_selection":
        num_digits = 1
        gather_hints = MODE_HINTS
    elif current_stage == "learning":
        if mode == "quiz" and quiz_waiting:
            num_digits = 1
            gather_hints = QUIZ_HINTS
        elif mode in ["explain", "revision"]:
            num_digits = 1
            gather_hints = MODE_HINTS

    gather_kwargs = {
        "input": "speech dtmf",
        "action": f"{BASE_URL}/handle-response",
        "timeout": 15,
        "numDigits": num_digits,
        "speechTimeout": "auto",
        "speechModel": "phone_call",
        "language": LANGUAGE_CODE
    }
    if gather_hints:
        gather_kwargs["hints"] = gather_hints

    gather = response.gather(**gather_kwargs)
    gather.say(ai_text, voice=VOICE_NAME, language=LANGUAGE_CODE)
    response.redirect(f"{BASE_URL}/handle-response")
    return Response(content=str(response), media_type="application/xml")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)

