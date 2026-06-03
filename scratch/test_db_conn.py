import os
import certifi
from pymongo import MongoClient
from dotenv import load_dotenv

# Load environment variables
env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.env")
load_dotenv(dotenv_path=env_path)

mongodb_uri = os.getenv("MONGODB_URI")
if not mongodb_uri:
    print("Error: MONGODB_URI not found in .env")
    exit(1)

print("--- Testing connection WITHOUT tlsAllowInvalidCertificates (original) ---")
try:
    client = MongoClient(
        mongodb_uri,
        tls=True,
        tlsCAFile=certifi.where(),
        serverSelectionTimeoutMS=3000
    )
    client.admin.command('ping')
    print("Success: Connected and pinged successfully!")
except Exception as e:
    print(f"Failed: {e}")

print("\n--- Testing connection WITH tlsAllowInvalidCertificates ---")
try:
    client = MongoClient(
        mongodb_uri,
        tls=True,
        tlsAllowInvalidCertificates=True,
        serverSelectionTimeoutMS=3000
    )
    client.admin.command('ping')
    print("Success: Connected and pinged successfully!")
except Exception as e:
    print(f"Failed: {e}")
