from flask import Flask, render_template, jsonify, request
from pymongo import MongoClient
from flask_cors import CORS
from datetime import datetime, timedelta

app = Flask(__name__)
CORS(app)

# MongoDB
client = MongoClient("mongodb://localhost:27017/")
db = client["vaccine"]
hospital_collection = db["schedule"]
user_collection = db["users"]

# Priority order
PRIORITY_ORDER = ["infant", "senior", "adult", "young"]

# Capacity limits per hospital
CAPACITY = {
    "infant": 10,
    "senior": 10,
    "adult": 5,
    "young": 5
}

# ---------------- Frontend ----------------

@app.route("/")
def welcome():
    return render_template("welcome.html")


@app.route("/index.html")
def index():
    return render_template("index.html")

@app.route("/hospital.html")
def result_page():
    return render_template("hospital.html")

# ---------------- APIs ----------------
# Book + auto-schedule
@app.route("/api/book", methods=["POST"])
def book_slot():
    data = request.get_json()
    user_collection.insert_one(data)

    # Auto-schedule for this user
    user_category = data.get("category", "").lower()
    user_city = data.get("city", "").lower()
    full_name = data.get("fullName")

    # Get hospitals in that city
    hospitals = list(hospital_collection.find({"Address": {"$regex": f"^{user_city}$", "$options": "i"}}, {"_id":0}))
    if not hospitals:
        scheduled_hospital = "No hospital in your city"
        scheduled_time = "-"
    else:
        # Initialize hospital capacities and next available times
        hospital_slots = []
        now = datetime.now()
        for h in hospitals:
            hospital_slots.append({
                "name": h["Hospital Name"],
                "capacity": {k: CAPACITY[k] for k in CAPACITY},
                "next_time": now
            })

        # Assign first hospital with available slot
        assigned = False
        for h in hospital_slots:
            if h["capacity"][user_category] > 0:
                scheduled_hospital = h["name"]
                scheduled_time = h["next_time"].strftime("%Y-%m-%d %H:%M:%S")
                h["next_time"] += timedelta(minutes=10)
                h["capacity"][user_category] -= 1
                assigned = True
                break
        if not assigned:
            scheduled_hospital = "No slot available"
            scheduled_time = "-"

        # Update user in MongoDB
        user_collection.update_one(
            {"fullName": full_name},
            {"$set": {"suggestedHospital": scheduled_hospital, "scheduledTime": scheduled_time}}
        )

    return jsonify({
        "status": "success",
        "fullName": full_name
    })

# Get single user
@app.route("/api/getUser/<string:fullName>")
def get_user(fullName):
    user = user_collection.find_one({"fullName": fullName}, {"_id":0})
    if not user:
        return jsonify({"status":"error","message":f"User '{fullName}' not found"})
    return jsonify(user)
if __name__ == "__main__":
    app.run(debug=True, port=5000)