import os
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")


def load_water_data() -> pd.DataFrame:
    """Synthetic demo observations (see scripts/make_demo_data.py). They carry no anomaly labels."""
    return pd.read_csv(os.path.join(DATA_DIR, "demo_water.csv"), dtype=str)


def load_energy_data() -> pd.DataFrame:
    return pd.read_csv(os.path.join(DATA_DIR, "demo_energy.csv"), dtype=str)


def load_waste_kb() -> dict:
    import json
    path = os.path.join(DATA_DIR, "waste_knowledge_base.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
