from flask import Flask, render_template, request, jsonify
from datetime import datetime

app = Flask(__name__)

# -----------------------------
# CONFIGURABLE HOSPITAL LIMITS
# -----------------------------
TOTAL_BEDS = 200
ICU_BED_RATIO = 0.15      # 15% ICU
MATERNITY_BED_RATIO = 0.10  # 10% Maternity
GENERAL_BED_RATIO = 0.75    # 75% General

# -----------------------------
# HELPER FUNCTIONS
# -----------------------------


def parse_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def compute_patient_flow(opd, current_er, current_inpatients,
                         season, staff_level, day_of_week):
    """
    Rule-based predictive model for ER + inpatients in next 24h.

    Returns:
        predicted_er_next_24h, predicted_inpatients_next_24h
    """

    # Base ER demand derived from OPD + current ER load
    er_base = 10 + 0.3 * opd + 0.6 * current_er

    # Base inpatient demand derived from OPD + current inpatients
    inp_base = 5 + 0.25 * opd + 0.4 * current_inpatients

    # Day-of-week adjustment (weekends more ER, weekdays more planned admissions)
    if day_of_week >= 5:  # Saturday, Sunday
        er_base *= 1.15     # more accidents/emergencies
        inp_base *= 0.95    # fewer elective admissions
    else:
        er_base *= 0.95
        inp_base *= 1.05

    # Season adjustment
    if season == "flu":
        er_base *= 1.25
        inp_base *= 1.20
    elif season == "holiday":
        er_base *= 1.10
        inp_base *= 0.90
    elif season == "monsoon":
        er_base *= 1.15
        inp_base *= 1.10

    # Staff level adjustment (if staff is low, capacity is affected,
    # which indirectly increases risk of backlog)
    if staff_level == "low":
        er_base *= 1.10
        inp_base *= 1.10
    elif staff_level == "high":
        er_base *= 0.95
        inp_base *= 0.95

    # Clip to non-negative and round
    predicted_er = max(0, round(er_base))
    predicted_inp = max(0, round(inp_base))

    return predicted_er, predicted_inp


def categorize_risk(value, low, medium, high):
    """Simple categorical risk level based on thresholds."""
    if value <= low:
        return "Low"
    elif value <= medium:
        return "Moderate"
    elif value <= high:
        return "High"
    return "Critical"


def optimize_beds(current_inpatients, predicted_inpatients):
    """
    Simple optimization heuristic to allocate beds across ICU, General, Maternity.

    Returns a dict with:
        total_beds, predicted_occupied, predicted_free,
        shortage, allocation (ICU, GENERAL, MATERNITY)
    """
    predicted_total_inpatients = current_inpatients + predicted_inpatients

    # Compute ideal bed allocation based on fixed ratios
    icu_capacity = int(TOTAL_BEDS * ICU_BED_RATIO)
    maternity_capacity = int(TOTAL_BEDS * MATERNITY_BED_RATIO)
    general_capacity = TOTAL_BEDS - icu_capacity - maternity_capacity

    # For simplicity, assume ICU = 15% of inpatients, maternity = 10%, rest general
    icu_demand = int(predicted_total_inpatients * ICU_BED_RATIO)
    maternity_demand = int(predicted_total_inpatients * MATERNITY_BED_RATIO)
    general_demand = predicted_total_inpatients - icu_demand - maternity_demand

    # Calculate shortages by department
    icu_shortage = max(0, icu_demand - icu_capacity)
    maternity_shortage = max(0, maternity_demand - maternity_capacity)
    general_shortage = max(0, general_demand - general_capacity)

    total_shortage = icu_shortage + maternity_shortage + general_shortage

    predicted_occupied = min(predicted_total_inpatients, TOTAL_BEDS)
    predicted_free = max(0, TOTAL_BEDS - predicted_occupied)

    allocation = {
        "icu_capacity": icu_capacity,
        "maternity_capacity": maternity_capacity,
        "general_capacity": general_capacity,
        "icu_demand": icu_demand,
        "maternity_demand": maternity_demand,
        "general_demand": general_demand,
        "icu_shortage": icu_shortage,
        "maternity_shortage": maternity_shortage,
        "general_shortage": general_shortage,
    }

    return {
        "total_beds": TOTAL_BEDS,
        "predicted_total_inpatients": predicted_total_inpatients,
        "predicted_occupied": predicted_occupied,
        "predicted_free": predicted_free,
        "total_shortage": total_shortage,
        "allocation": allocation,
    }


# -----------------------------
# ROUTES
# -----------------------------


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/predict", methods=["POST"])
def api_predict():
    data = request.get_json() or {}

    date_str = data.get("date")
    opd = parse_int(data.get("opd"))
    current_er = parse_int(data.get("current_er"))
    current_inpatients = parse_int(data.get("current_inpatients"))
    season = data.get("season", "normal")
    staff_level = data.get("staff_level", "normal")

    # Parse date to get day of week
    try:
        if date_str:
            dt = datetime.strptime(date_str, "%Y-%m-%d")
        else:
            dt = datetime.now()
        day_of_week = dt.weekday()  # Monday=0, Sunday=6
    except Exception:
        dt = datetime.now()
        day_of_week = dt.weekday()

    # Predict patient flow
    predicted_er, predicted_inp = compute_patient_flow(
        opd=opd,
        current_er=current_er,
        current_inpatients=current_inpatients,
        season=season,
        staff_level=staff_level,
        day_of_week=day_of_week,
    )

    # Bed optimization
    bed_stats = optimize_beds(
        current_inpatients=current_inpatients,
        predicted_inpatients=predicted_inp,
    )

    # Risk categorization for quick visualization
    er_risk = categorize_risk(predicted_er, low=15, medium=30, high=50)
    bed_occupancy_percent = (
        bed_stats["predicted_occupied"] / bed_stats["total_beds"] * 100
        if bed_stats["total_beds"] > 0
        else 0
    )
    bed_risk = categorize_risk(bed_occupancy_percent, low=60, medium=85, high=95)

    suggestions = []

    if er_risk in ["High", "Critical"]:
        suggestions.append(
            "Prepare surge protocol for ER: keep extra triage staff and fast-track minor cases."
        )
    if bed_stats["total_shortage"] > 0:
        suggestions.append(
            "Consider early discharge for stable patients and convert step-down beds to temporary ICU/General beds."
        )
    if staff_level == "low":
        suggestions.append(
            "Staff level is low: request additional staff or reschedule elective procedures."
        )
    if not suggestions:
        suggestions.append(
            "Capacity looks manageable. Maintain normal operations and monitor real-time dashboards."
        )

    response = {
        "input_summary": {
            "date": dt.strftime("%Y-%m-%d"),
            "opd": opd,
            "current_er": current_er,
            "current_inpatients": current_inpatients,
            "season": season,
            "staff_level": staff_level,
        },
        "predictions": {
            "predicted_er_next_24h": predicted_er,
            "predicted_inpatients_next_24h": predicted_inp,
            "er_risk_level": er_risk,
            "bed_occupancy_percent": round(bed_occupancy_percent, 1),
            "bed_risk_level": bed_risk,
        },
        "beds": bed_stats,
        "suggestions": suggestions,
    }

    return jsonify(response)


if __name__ == "__main__":
    app.run(debug=True)
