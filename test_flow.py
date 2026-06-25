import os
from main import get_ai_response, sessions, session_state
from dotenv import load_dotenv

load_dotenv()

# Simulate a call
call_sid = "test_call_123"
phone = "+919876543210"

print("\n--- TURN 1 ---")
user_input = "Mujhe naukri dhoondni hai. Main driving karta hoon, Hubli mein kuch hai kya?"
print(f"User: {user_input}")
response = get_ai_response(call_sid, user_input, phone)
print(f"AI: {response}")
print(f"State: {session_state[call_sid]}\n")

print("--- TURN 2 ---")
user_input = "Doosre wale ke baare mein bataiye."
print(f"User: {user_input}")
response = get_ai_response(call_sid, user_input, phone)
print(f"AI: {response}")
print(f"State: {session_state[call_sid]}\n")

print("--- TURN 3 ---")
user_input = "Haan, kar do."
print(f"User: {user_input}")
response = get_ai_response(call_sid, user_input, phone)
print(f"AI: {response}")
print(f"State: {session_state[call_sid]}\n")

print("--- TURN 4 ---")
user_input = "Nahi, bas itna hi. Dhanyavaad."
print(f"User: {user_input}")
response = get_ai_response(call_sid, user_input, phone)
print(f"AI: {response}")
print(f"State: {session_state[call_sid]}\n")

