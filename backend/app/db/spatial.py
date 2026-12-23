import json
from typing import Any, Optional

from pyproj import CRS, Geod, Transformer
from shapely.geometry import mapping, shape
from shapely.ops import transform
from shapely.validation import explain_validity
from sqlalchemy import Text, func
from sqlalchemy.types import TypeDecorator, UserDefinedType

WGS84_GEOD = Geod(ellps="WGS84")


class PostGISGeometry(UserDefinedType):
    """Native PostGIS geometry(TYPE, SRID) column using ST_GeomFromGeoJSON / ST_AsGeoJSON."""

    cache_ok = True

    def __init__(self, geometry_type: str = "GEOMETRY", srid: int = 4326) -> None:
        self.geometry_type = geometry_type.upper()
        self.srid = srid

    def get_col_spec(self, **kw: Any) -> str:
        return f"geometry({self.geometry_type}, {self.srid})"

    def bind_expression(self, bindvalue: Any) -> Any:
        return func.ST_SetSRID(func.ST_GeomFromGeoJSON(bindvalue), self.srid)

    def column_expression(self, col: Any) -> Any:
        return func.ST_AsGeoJSON(col)

    def bind_processor(self, dialect: Any):
        def process(value: Optional[dict | str]) -> Optional[str]:
            if value is None:
                return None
            if isinstance(value, str):
                return value
            return json.dumps(value, ensure_ascii=False)

        return process

    def result_processor(self, dialect: Any, coltype: Any):
        def process(value: Optional[str | dict]) -> Optional[dict]:
            if value is None:
                return None
            if isinstance(value, dict):
                return value
            return json.loads(value)

        return process


class SQLiteGeoJSON(TypeDecorator):
    """Portable GeoJSON column fallback for fast SQLite unit/integration tests."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Optional[dict | str], dialect: Any) -> Optional[str]:
        if value is None:
            return None
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False)

    def process_result_value(self, value: Optional[str | dict], dialect: Any) -> Optional[dict]:
        if value is None:
            return None
        if isinstance(value, dict):
            return value
        return json.loads(value)


def SpatialGeometry(geometry_type: str = "GEOMETRY", srid: int = 4326):
    """Returns native PostGIS geometry(TYPE, 4326) on PostgreSQL, or GeoJSON Text on SQLite."""
    return PostGISGeometry(geometry_type=geometry_type, srid=srid).with_variant(SQLiteGeoJSON(), "sqlite")


def normalize_crs_string(crs_str: Optional[str]) -> str:
    if not crs_str or not str(crs_str).strip():
        raise ValueError("سیستم تصویر (CRS) مشخص نشده است.")
    raw = str(crs_str).strip()
    upper = raw.upper()
    if upper in {"CRS84", "URN:OGC:DEF:CRS:OGC:1.3:CRS84", "EPSG:4326", "URN:OGC:DEF:CRS:EPSG::4326", "WGS84"}:
        return "EPSG:4326"
    try:
        parsed = CRS.from_user_input(raw)
        epsg = parsed.to_epsg()
        return f"EPSG:{epsg}" if epsg else parsed.to_string()
    except Exception as exc:
        raise ValueError(f"سیستم تصویر (CRS) ناشناخته یا نامعتبر است: '{raw}'") from exc


def validate_and_normalize_geojson_geometry(
    geom_dict: dict,
    expected_types: Optional[set[str]] = None,
    source_crs: str = "EPSG:4326",
) -> tuple[dict, list[float], float]:
    """
    Validates a GeoJSON geometry dict and transforms from source_crs to EPSG:4326 if needed.
    Returns (normalized_wgs84_geojson_dict, bbox [minx, miny, maxx, maxy], geodesic_area_ha).
    Raises ValueError on invalid CRS, invalid geometry, or out-of-range WGS84 coordinates.
    """
    if not isinstance(geom_dict, dict) or "type" not in geom_dict or "coordinates" not in geom_dict:
        raise ValueError("ساختار هندسه GeoJSON نامعتبر است (فیلدهای type و coordinates الزامی هستند).")

    norm_crs = normalize_crs_string(source_crs)

    try:
        geom = shape(geom_dict)
    except Exception as exc:
        raise ValueError(f"خطا در تفسیر هندسه: {exc}") from exc

    if geom.is_empty:
        raise ValueError("هندسه خالی (Empty Geometry) مجاز نیست.")

    if not geom.is_valid:
        reason = explain_validity(geom)
        raise ValueError(f"هندسه از نظر توپولوژی نامعتبر است: {reason}")

    if expected_types and geom.geom_type not in expected_types:
        raise ValueError(f"نوع هندسه باید یکی از {sorted(expected_types)} باشد، اما '{geom.geom_type}' دریافت شد.")

    if norm_crs != "EPSG:4326":
        try:
            transformer = Transformer.from_crs(norm_crs, "EPSG:4326", always_xy=True)
            geom = transform(transformer.transform, geom)
        except Exception as exc:
            raise ValueError(f"خطا در تبدیل مختصات از {norm_crs} به EPSG:4326: {exc}") from exc

    minx, miny, maxx, maxy = geom.bounds
    if minx < -180.0 or maxx > 180.0 or miny < -90.0 or maxy > 90.0:
        raise ValueError(
            f"مختصات خارج از محدوده استاندارد WGS84 (EPSG:4326) است: [{minx:.4f}, {miny:.4f}, {maxx:.4f}, {maxy:.4f}]."
        )

    area_ha = 0.0
    if geom.geom_type in {"Polygon", "MultiPolygon"}:
        area_m2, _ = WGS84_GEOD.geometry_area_perimeter(geom)
        area_ha = round(abs(area_m2) / 10_000.0, 2)

    normalized = mapping(geom)
    normalized_json = json.loads(json.dumps(normalized))
    bbox = [round(minx, 6), round(miny, 6), round(maxx, 6), round(maxy, 6)]
    return normalized_json, bbox, area_ha
