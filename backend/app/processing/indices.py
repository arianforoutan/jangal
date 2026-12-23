from typing import Any, Optional

from app.models.enums import MetricType


def compute_ndvi(nir: float, red: float) -> Optional[float]:
    """
    Computes Normalized Difference Vegetation Index:
    NDVI = (NIR - Red) / (NIR + Red)
    """
    denom = nir + red
    if abs(denom) < 1e-9:
        return None
    val = (nir - red) / denom
    return round(max(-1.0, min(1.0, float(val))), 4)


def compute_ndmi(nir: float, swir: float) -> Optional[float]:
    """
    Computes Normalized Difference Moisture Index:
    NDMI = (NIR - SWIR) / (NIR + SWIR)
    """
    denom = nir + swir
    if abs(denom) < 1e-9:
        return None
    val = (nir - swir) / denom
    return round(max(-1.0, min(1.0, float(val))), 4)


def compute_ndre(nir: float, red_edge: float) -> Optional[float]:
    """
    Computes Normalized Difference Red-Edge Index:
    NDRE = (B08 - B05) / (B08 + B05)
    """
    denom = nir + red_edge
    if abs(denom) < 1e-9:
        return None
    val = (nir - red_edge) / denom
    return round(max(-1.0, min(1.0, float(val))), 4)


def resolve_record_metric_value(record: dict[str, Any], metric: str) -> Optional[float]:
    """
    Extracts or computes the requested metric from a validated observation record
    using real spectral band formulas when band reflectances are available.
    Never invents synthetic values.
    """
    m = metric.upper()
    if m == MetricType.NDVI.value:
        if record.get("ndvi") is not None:
            return round(float(record["ndvi"]), 4)
        if record.get("nir") is not None and record.get("red") is not None:
            return compute_ndvi(float(record["nir"]), float(record["red"]))
        return None

    if m == MetricType.NDMI.value:
        if record.get("ndmi") is not None:
            return round(float(record["ndmi"]), 4)
        if record.get("nir") is not None and record.get("swir") is not None:
            return compute_ndmi(float(record["nir"]), float(record["swir"]))
        return None

    if m == MetricType.CANOPY_CHANGE.value:
        if record.get("canopy_cover") is not None:
            # Normalize percentage [0..100] to [0..1] if > 1.0 for consistent ratio analysis, or keep percentage
            val = float(record["canopy_cover"])
            return round(val / 100.0 if val > 1.5 else val, 4)
        return None

    return None
