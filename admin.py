from flask import Flask, render_template, jsonify, request
from pymongo import MongoClient
from flask_cors import CORS
from datetime import datetime, timedelta
import heapq  # Priority queue

app = Flask(__name__)
CORS(app)

# ---------------- MongoDB ----------------
client = MongoClient("mongodb://localhost:27017/")
db = client["vaccine"]
hospital_collection = db["schedule"]
user_collection = db["users"]

# ---------------- PRIORITIES + LIMITS ----------------
PRIORITY_ORDER = ["infant", "senior", "elder", "young"]
HOSPITAL_LIMITS = {
    "infant": 10,
    "senior": 10,
    "elder": 5,
    "young": 5
}

# ---------------- ROUTES ----------------
@app.route("/")
def admin_panel():
    return render_template("admin.html")



@app.route("/api/hospitals")
def get_hospitals():
    hospitals = list(hospital_collection.find({}, {"_id": 0}))
    return jsonify(hospitals)

@app.route("/api/users")
def get_users():
    users = list(user_collection.find({}, {"_id": 0}))
    return jsonify(users)

# ---------------- Get single user result ----------------
# Get single user by fullName
@app.route("/api/getUser/<string:fullName>")
def get_user(fullName):
    user = user_collection.find_one({"fullName": fullName}, {"_id": 0})
    if not user:
        return jsonify({"status": "error", "message": f"User '{fullName}' not found"})
    return jsonify(user)


# ---------------- Optional: Result Page Rendering ----------------
@app.route("/result/<username>")
def result_page(username):
    return render_template("result.html")


@app.route("/api/book", methods=["POST"])
def book_slot():
    data = request.get_json()
    user_collection.insert_one(data)
    return jsonify({"status": "success"})


# ---------------- SCHEDULING LOGIC ----------------
@app.route("/api/scheduleAll", methods=["POST"])
def schedule_all_users():
    hospitals = list(hospital_collection.find({}, {"_id": 0}))
    users = list(user_collection.find({}, {"_id": 0}))

    if not hospitals or not users:
        return jsonify({"status": "error", "message": "No hospitals or users found"}), 400

    heap = []
    for i, u in enumerate(users):
        category = u.get("category", "").lower()
        priority = PRIORITY_ORDER.index(category) if category in PRIORITY_ORDER else len(PRIORITY_ORDER)
        heapq.heappush(heap, (priority, i, u))

    scheduled_users = []
    base_time = datetime.now()

    while heap:
        _, _, user = heapq.heappop(heap)
        category = user.get("category", "").lower()
        user_city = user.get("city", "").lower()

        # 🔹 Filter hospitals in the same city
        city_hospitals = [h for h in hospitals if user_city in h.get("Address", "").lower()]
        if not city_hospitals:
            scheduled_users.append({
                "user": user["fullName"],
                "hospital": "No hospital in your city",
                "scheduledTime": "N/A",
                "category": category
            })
            continue

        # Track capacity per hospital in this city
        hospital_capacity = {h.get("Hospital Name"): {cat: 0 for cat in HOSPITAL_LIMITS.keys()} for h in city_hospitals}

        # Round-robin index
        hospital_index = 0
        assigned_hospital = None

        # Assign hospital with available slot
        for _ in range(len(city_hospitals)):
            hospital = city_hospitals[hospital_index]
            h_name = hospital.get("Hospital Name")
            if hospital_capacity[h_name][category] < HOSPITAL_LIMITS[category]:
                assigned_hospital = h_name
                hospital_capacity[h_name][category] += 1
                hospital_index = (hospital_index + 1) % len(city_hospitals)
                break
            hospital_index = (hospital_index + 1) % len(city_hospitals)

        if not assigned_hospital:
            scheduled_users.append({
                "user": user["fullName"],
                "hospital": "No slot available in your city",
                "scheduledTime": "N/A",
                "category": category
            })
            continue

        # Assign unique time slot
        capacity_used = hospital_capacity[assigned_hospital][category]
        scheduled_time = base_time
        if category == "infant":
            scheduled_time += timedelta(minutes=capacity_used * 30)
        elif category == "senior":
            scheduled_time += timedelta(minutes=capacity_used * 45)
        elif category == "elder":
            scheduled_time += timedelta(weeks=capacity_used)
        else:
            scheduled_time += timedelta(weeks=capacity_used * 3)

        # Update MongoDB
        user_collection.update_one(
            {"fullName": user["fullName"]},
            {"$set": {
                "suggestedHospital": assigned_hospital,
                "scheduledTime": scheduled_time.strftime("%Y-%m-%d %H:%M:%S")
            }}
        )

        scheduled_users.append({
            "user": user["fullName"],
            "hospital": assigned_hospital,
            "scheduledTime": scheduled_time.strftime("%Y-%m-%d %H:%M:%S"),
            "category": category
        })

    return jsonify({"status": "success", "scheduledUsers": scheduled_users})



if __name__ == "__main__":
    app.run(debug=True, port=5100)
