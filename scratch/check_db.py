import os
import certifi
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()
uri = os.getenv("MONGODB_URI")
client = MongoClient(uri, tls=True, tlsCAFile=certifi.where())
db = client["callsakhi"]
coll = db["knowledge"]

# Print document keys and values for a few docs
docs = list(coll.find({}, {"embedding": 0}).limit(10))
print("--- FIRST 10 DOCUMENTS (WITHOUT EMBEDDINGS) ---")
for i, d in enumerate(docs):
    print(f"\nDoc {i+1}:")
    print(d)

print("\n--- CHECK FOR CHEMICAL REACTIONS DOCUMENTS ---")
chem_doc = coll.find_one({"source": {"$regex": "Chemical Reactions", "$options": "i"}}, {"embedding": 0})
print("Chem Doc found:", chem_doc)

print("\n--- ALL UNIQUE SOURCES ---")
print(coll.distinct("source"))
