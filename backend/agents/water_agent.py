"""Water Leakage Agent: the demo configuration around the shared analysis in core.anomaly_detection."""
from core.anomaly_detection import resource_result
from core.data_processor import detect_analysis_level, validate_water_df
from core.simulation import load_water_data

WATER_COST_PER_LITER = 0.05


def analyze_water(df=None, is_uploaded: bool = False, analysis_level_info: dict = None, *, rate=WATER_COST_PER_LITER,
                  tariff_source="Reference estimate; replace with facility invoice."):
    """Without `df`, analyse the bundled synthetic demo file through the same validator and detector as an upload."""
    if df is None:
        df, info = validate_water_df(load_water_data())
        if not info["valid"]:
            raise RuntimeError("The bundled demo file failed validation.")
    return resource_result(df, analysis_level_info or detect_analysis_level(df), water=True, rate=rate,
                           tariff_source=tariff_source, uploaded=is_uploaded)
