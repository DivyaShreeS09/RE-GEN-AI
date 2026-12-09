"""Energy Optimization Agent: the demo configuration around the shared analysis in core.anomaly_detection."""
from core.anomaly_detection import resource_result
from core.data_processor import detect_analysis_level, validate_energy_df
from core.simulation import load_energy_data

ELECTRICITY_COST_PER_KWH = 8.0


def analyze_energy(df=None, is_uploaded: bool = False, analysis_level_info: dict = None, *, rate=ELECTRICITY_COST_PER_KWH,
                   tariff_source="Reference estimate; replace with facility invoice."):
    """Without `df`, analyse the bundled synthetic demo file through the same validator and detector as an upload."""
    if df is None:
        df, info = validate_energy_df(load_energy_data())
        if not info["valid"]:
            raise RuntimeError("The bundled demo file failed validation.")
    return resource_result(df, analysis_level_info or detect_analysis_level(df), water=False, rate=rate,
                           tariff_source=tariff_source, uploaded=is_uploaded)
