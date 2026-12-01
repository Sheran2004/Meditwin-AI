"""Simple, published screening tools a patient or nurse can use. Pure arithmetic, no AI."""


def bmi(height_cm: float, weight_kg: float) -> float:
    return weight_kg / ((height_cm / 100) ** 2)


def bmi_category_asia(b: float) -> str:
    """WHO Asia-Pacific cut-offs (used in India)."""
    if b < 18.5: return "Underweight"
    if b < 23: return "Normal"
    if b < 25: return "Overweight (at risk)"
    if b < 30: return "Obese class I"
    return "Obese class II"


def bp_category(sbp: int, dbp: int) -> str:
    """ACC/AHA 2017 categories."""
    if sbp > 180 or dbp > 120: return "Hypertensive crisis — seek urgent care if symptoms or repeat reading stays this high"
    if sbp >= 140 or dbp >= 90: return "Stage 2 hypertension range"
    if sbp >= 130 or dbp >= 80: return "Stage 1 hypertension range"
    if sbp >= 120: return "Elevated"
    return "Normal"


def idrs(age: int, waist_cm: float, sex: str, activity: str, family_history: str) -> dict:
    """
    Indian Diabetes Risk Score (Mohan et al., MDRF). Age: <35=0, 35-49=20, >=50=30.
    Waist F: <80=0, 80-89=10, >=90=20; M: <90=0, 90-99=10, >=100=20.
    Activity: vigorous=0, moderate=10, mild=20, sedentary=30. Family history: none=0, one parent=10, both=20.
    """
    a = 0 if age < 35 else (20 if age < 50 else 30)
    if sex == "F":
        w = 0 if waist_cm < 80 else (10 if waist_cm < 90 else 20)
    else:
        w = 0 if waist_cm < 90 else (10 if waist_cm < 100 else 20)
    act = {"vigorous": 0, "moderate": 10, "mild": 20, "sedentary": 30}[activity]
    fam = {"none": 0, "one_parent": 10, "both_parents": 20}[family_history]
    score = a + w + act + fam
    if score >= 60:
        cat, advice = "High risk", "Get a fasting glucose / HbA1c blood test soon and discuss the result with a physician."
    elif score >= 30:
        cat, advice = "Moderate risk", "Consider a glucose / HbA1c test this year. Daily activity and weight control reduce risk."
    else:
        cat, advice = "Low risk", "Keep a healthy diet and stay active; re-check every few years or if symptoms appear."
    return {"score": score, "category": cat, "advice": advice, "breakdown": {"age": a, "waist": w, "activity": act, "family_history": fam},
            "note": "A screening score, not a diagnosis. Only a blood test can confirm diabetes."}
