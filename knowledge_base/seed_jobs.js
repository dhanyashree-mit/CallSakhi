// seed_jobs.js
// Run with: node seed_jobs.js
// Requires: npm install mongodb

const { MongoClient } = require("mongodb");
const fs = require("fs");

const MONGO_URI = "YOUR_MONGODB_ATLAS_CONNECTION_STRING"; // <-- paste your Atlas URI here
const DB_NAME = "redrob_aawaz";
const COLLECTION_NAME = "jobs";

async function seed() {
  const client = new MongoClient(MONGO_URI);
  try {
    await client.connect();
    const db = client.db(DB_NAME);
    const collection = db.collection(COLLECTION_NAME);

    // Clear existing data (safe for repeated test runs)
    await collection.deleteMany({});

    const jobs = JSON.parse(fs.readFileSync("./redrob_aawaz_jobs.json", "utf-8"));
    const result = await collection.insertMany(jobs);

    console.log(`Inserted ${result.insertedCount} job records into ${DB_NAME}.${COLLECTION_NAME}`);

    // Optional: create a simple text index for keyword search (skill + location)
    await collection.createIndex({ skill: "text", location: "text", title: "text" });
    console.log("Text index created on skill, location, title");

  } catch (err) {
    console.error("Error seeding database:", err);
  } finally {
    await client.close();
  }
}

seed();

/* 
USAGE NOTES FOR PERSON 2:

1. Replace MONGO_URI above with your actual MongoDB Atlas connection string
   (same one CallSakhi already uses, but point DB_NAME to a fresh "redrob_aawaz" database
   so you don't touch CallSakhi's real data).

2. Place redrob_aawaz_jobs.json in the same folder as this script.

3. Run: node seed_jobs.js

4. To query jobs later in your backend (simple keyword search, no need for fancy vector embeddings
   at only 20 records):

   const matches = await db.collection("jobs").find({
     $text: { $search: `${skill} ${location}` }
   }).toArray();

   OR even simpler, regex-based matching (more forgiving with partial words):

   const matches = await db.collection("jobs").find({
     skill: { $regex: skill, $options: "i" },
     location: { $regex: location, $options: "i" }
   }).toArray();

5. For the "applications" write-back collection, no need to pre-seed it - 
   just insert into a new "applications" collection when a caller says yes:

   await db.collection("applications").insertOne({
     name: callerName,
     skill: extractedSkill,
     location: extractedLocation,
     job_id: jobId,
     job_applied: jobTitle,
     consent: true,
     timestamp: new Date()
   });
*/
