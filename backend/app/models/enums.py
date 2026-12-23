from enum import Enum


class UserRole(str, Enum):
    ADMIN = "admin"
    EXPERT = "expert"
    DATA_MANAGER = "data_manager"
    VIEWER = "viewer"


class ProjectStatus(str, Enum):
    ACTIVE = "active"
    DRAFT = "draft"
    ARCHIVED = "archived"


class DatasetType(str, Enum):
    VECTOR = "vector"
    RASTER = "raster"
    TABULAR = "tabular"
    FIELD_SAMPLES = "field_samples"


class DatasetFormat(str, Enum):
    GEOJSON = "geojson"
    CSV = "csv"
    EXCEL = "excel"
    GEOTIFF = "geotiff"
    SHAPEFILE = "shapefile"
    GEOPACKAGE = "geopackage"


class ValidationStatus(str, Enum):
    PENDING = "pending"
    VALID = "valid"
    QUARANTINED = "quarantined"
    INVALID = "invalid"
    UNSUPPORTED_PARTIAL = "unsupported_partial"


class DataQualityLevel(str, Enum):
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INSUFFICIENT = "insufficient"
    UNKNOWN = "unknown"


class JobStatus(str, Enum):
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    PROCESSING = "processing"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    STOPPED_QUALITY = "stopped_quality"


class MetricType(str, Enum):
    NDVI = "NDVI"
    NDMI = "NDMI"
    NDRE = "NDRE"
    MULTI_INDEX = "MULTI_INDEX"
    CANOPY_CHANGE = "CANOPY_CHANGE"


class SceneDownloadStatus(str, Enum):
    DISCOVERED = "discovered"
    QUEUED = "queued"
    DOWNLOADING = "downloading"
    DOWNLOADED = "downloaded"
    PROCESSED = "processed"
    FAILED = "failed"
    SKIPPED_LOW_COVERAGE = "skipped_low_coverage"


class RasterProductType(str, Enum):
    RGB = "RGB"
    FALSE_COLOR = "FALSE_COLOR"
    NDVI = "NDVI"
    NDMI = "NDMI"
    NDRE = "NDRE"
    SCL_MASK = "SCL_MASK"
    TEMPORAL_CHANGE = "TEMPORAL_CHANGE"


class AnomalyWorkflowStatus(str, Enum):
    """Expert workflow statuses strictly matching Section 8 & PRD 3-4."""

    NEW = "new"
    UNDER_REVIEW = "under_review"
    NEEDS_FIELD_VISIT = "needs_field_visit"
    FIELD_VISIT_COMPLETED = "field_visit_completed"
    APPROVED = "approved"
    REJECTED = "rejected"
    CLOSED = "closed"


class ReviewActionType(str, Enum):
    START_REVIEW = "start_review"
    APPROVE = "approve"
    REJECT = "reject"
    REQUEST_MORE_INFO = "request_more_info"
    REFER_FIELD_VISIT = "refer_field_visit"
    RECORD_VISIT = "record_visit"
    CLOSE = "close"
    REOPEN = "reopen"
    ADD_NOTE = "add_note"


class FieldVisitResult(str, Enum):
    DECLINE_OBSERVED_BIOTIC_SUSPECTED = "decline_observed_biotic_suspected"
    DECLINE_OBSERVED_ABIOTIC_SUSPECTED = "decline_observed_abiotic_suspected"
    DROUGHT_STRESS_OBSERVED = "drought_stress_observed"
    FALSE_POSITIVE_PHENOLOGY = "false_positive_phenology"
    LOGGING_OR_FIRE_DAMAGE = "logging_or_fire_damage"
    NO_SIGNIFICANT_CHANGE = "no_significant_change"
    INCONCLUSIVE_NEEDS_FOLLOWUP = "inconclusive_needs_followup"


class CanopyCondition(str, Enum):
    HEALTHY = "healthy"
    LIGHT_THINNING = "light_thinning"
    MODERATE_DIEBACK = "moderate_dieback"
    SEVERE_DIEBACK = "severe_dieback"


class SeverityLevel(str, Enum):
    NONE = "none"
    LOW = "low"
    MODERATE = "moderate"
    HIGH = "high"
