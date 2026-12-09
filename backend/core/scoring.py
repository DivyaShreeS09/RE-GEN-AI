REGEN_SCORE_WEIGHTS = {
    "waste": 0.20,
    "water": 0.20,
    "energy": 0.20,
    "co2": 0.15,
    "urgency": 0.15,
    "feasibility": 0.10,
}


def calculate_regen_score(waste_score, water_score, energy_score, co2_score, urgency_score, feasibility_score):
    raw = (
        waste_score * REGEN_SCORE_WEIGHTS["waste"]
        + water_score * REGEN_SCORE_WEIGHTS["water"]
        + energy_score * REGEN_SCORE_WEIGHTS["energy"]
        + co2_score * REGEN_SCORE_WEIGHTS["co2"]
        + urgency_score * REGEN_SCORE_WEIGHTS["urgency"]
        + feasibility_score * REGEN_SCORE_WEIGHTS["feasibility"]
    )
    return round(min(max(raw, 0), 100), 1)


# Heuristic divisors: weekly-equivalent excess that costs one point of a 0-100 saving-potential score.
WATER_DIVISOR_L, ENERGY_DIVISOR_KWH = 10, 5


def saving_potential(excess, period_days, divisor):
    """0-100: 100 less the weekly-equivalent excess over the divisor. Shared by the demo and facility scores."""
    return max(0.0, min(100.0, 100 - excess * 7 / period_days / divisor))


def severity_label(score: float) -> str:
    if score >= 80:
        return "Excellent"
    elif score >= 60:
        return "Good"
    elif score >= 40:
        return "Moderate"
    elif score >= 20:
        return "Poor"
    return "Critical"


