import sys
import os

# Import main.py elements
sys.path.append(os.path.abspath(os.path.dirname(__file__) + "/.."))
from main import app
from fastapi.testclient import TestClient

client = TestClient(app)

print("--- Testing /voice-callback locally ---")
try:
    response = client.post("/voice-callback?CallSid=test_sid")
    print(f"Status Code: {response.status_code}")
    print("Response Content:")
    print(response.text)
except Exception as e:
    print(f"Exception during call: {e}")
