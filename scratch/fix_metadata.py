import os
import certifi
from pymongo import MongoClient
from dotenv import load_dotenv

load_dotenv()
uri = os.getenv("MONGODB_URI")
client = MongoClient(uri, tls=True, tlsCAFile=certifi.where())
db = client["callsakhi"]
coll = db["knowledge"]

def normalize(text):
    return str(text).lower().strip().replace("&", "and")

pdf_files = [
    "Acids, Bases and Salts.pdf",
    "Carbon and its Compounds.pdf",
    "Chemical Reactions and Equations.pdf",
    "Control and Coordination.pdf",
    "Electricity.pdf",
    "Heredity.pdf",
    "How do Organisms Reproduce.pdf",
    "Life Processes.pdf",
    "Light – Reflection and Refraction.pdf",
    "Magnetic Effects of Electric Current.pdf",
    "Metals and Non-metals.pdf",
    "Our Environment.pdf",
    "The Human Eye and the Colourful World.pdf"
]

print("Starting bulk update...")
for pdf in pdf_files:
    basename = pdf.replace(".pdf", "")
    chapter_name = normalize(basename)
    # Match source ending with the filename or containing it
    query = {"source": {"$regex": basename.replace(" – ", ".*").replace(" - ", ".*"), "$options": "i"}}
    res = coll.update_many(query, {"$set": {"chapter": chapter_name}})
    print(f"Updated '{chapter_name}': matched {res.matched_count}, modified {res.modified_count}")

print("Unique chapters now:")
print(coll.distinct("chapter"))
