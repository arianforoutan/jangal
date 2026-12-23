export type UserRole = 'admin' | 'expert' | 'data_manager' | 'viewer';

export interface User {
  id: number;
  username: string;
  full_name: string;
  email?: string | null;
  role: UserRole;
  is_active: boolean;
  last_login_at?: string | null;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_at: string;
  user: User;
}

export interface GeoJSONGeometry {
  type: string;
  coordinates: unknown;
}

export interface Area {
  id: number;
  project_id: number;
  project_name?: string | null;
  name: string;
  description?: string | null;
  geom: GeoJSONGeometry;
  crs: string;
  area_ha: number;
  bbox_json?: number[] | null;
  is_official_boundary: boolean;
  is_demo: boolean;
  monitoring_start_date?: string | null;
  scenes_count?: number;
  processed_scenes_count?: number;
  created_at: string;
}

export interface Project {
  id: number;
  code: string;
  name: string;
  description?: string | null;
  region_name?: string | null;
  status: 'active' | 'draft' | 'archived';
  is_demo: boolean;
  created_by_id?: number | null;
  created_at: string;
  updated_at: string;
  areas_count: number;
  datasets_count: number;
  anomalies_count: number;
}

export interface ProjectDetail extends Project {
  areas: Area[];
}

export interface DataFileInfo {
  id: number;
  original_name: string;
  mime_type: string;
  extension: string;
  size_bytes: number;
  checksum_sha256: string;
  created_at: string;
}

export interface ValidationErrorItem {
  item: string;
  code: string;
  message: string;
}

export interface Dataset {
  id: number;
  code: string;
  project_id?: number | null;
  area_id?: number | null;
  name: string;
  description?: string | null;
  dataset_type: string;
  file_format: string;
  source: string;
  acquisition_date?: string | null;
  period_label?: string | null;
  file_id?: number | null;
  crs?: string | null;
  bbox_json?: number[] | null;
  feature_count: number;
  validation_status: 'pending' | 'valid' | 'quarantined' | 'invalid' | 'unsupported_partial';
  quality_level: string;
  quality_flags_json: string[];
  validation_errors_json: ValidationErrorItem[];
  metadata_json: Record<string, unknown>;
  is_demo: boolean;
  created_at: string;
  data_file?: DataFileInfo | null;
}

export interface DatasetDetail extends Dataset {
  sample_records: Record<string, unknown>[];
}

export interface AnalysisRun {
  id: number;
  code: string;
  job_id: string;
  project_id: number;
  area_id: number;
  metric: 'NDVI' | 'NDMI' | 'NDRE' | 'MULTI_INDEX' | 'CANOPY_CHANGE';
  baseline_period: string;
  comparison_period: string;
  method: string;
  version: string;
  input_dataset_ids_json: number[];
  params_json: Record<string, unknown>;
  description?: string | null;
  status: 'queued' | 'downloading' | 'processing' | 'running' | 'completed' | 'failed' | 'cancelled' | 'stopped_quality';
  progress_percent: number;
  current_stage: string;
  summary_json: Record<string, unknown>;
  error_message?: string | null;
  is_demo: boolean;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface JobStatusInfo {
  job_id: string;
  analysis_run_id: number;
  analysis_code: string;
  status: string;
  progress_percent: number;
  current_stage: string;
  method_version: string;
  error_message?: string | null;
  summary_json: Record<string, unknown>;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export type AnomalyStatus =
  | 'new'
  | 'under_review'
  | 'needs_field_visit'
  | 'field_visit_completed'
  | 'approved'
  | 'rejected'
  | 'closed';

export interface AnomalyListItem {
  id: number;
  code: string;
  analysis_run_id: number;
  analysis_code: string;
  project_id: number;
  project_name: string;
  area_id: number;
  area_name: string;
  location_title: string;
  area_ha: number;
  metric: string;
  baseline_value: number;
  comparison_value: number;
  change_value: number;
  algorithm_signal: string;
  priority_score: number;
  priority_label: string;
  data_quality: string;
  method_version: string;
  status: AnomalyStatus;
  is_demo: boolean;
  created_at: string;
  updated_at: string;
}

export interface PaginatedAnomalies {
  items: AnomalyListItem[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface ReviewEvent {
  id: number;
  anomaly_id: number;
  action: string;
  from_status: string;
  to_status: string;
  comment: string;
  actor_id?: number | null;
  actor_name?: string | null;
  created_at: string;
}

export interface AttachmentInfo {
  id: number;
  owner_type: string;
  owner_id: number;
  file_id: number;
  caption?: string | null;
  created_at: string;
  data_file?: DataFileInfo | null;
}

export interface FieldVisit {
  id: number;
  anomaly_id: number;
  anomaly_code?: string | null;
  location_title?: string | null;
  visit_date: string;
  observer_id?: number | null;
  observer_name: string;
  result: string;
  canopy_condition: string;
  severity?: string | null;
  notes?: string | null;
  geom?: GeoJSONGeometry | null;
  crs: string;
  created_at: string;
  attachments: AttachmentInfo[];
}

export interface AnomalyDetail extends AnomalyListItem {
  geom: GeoJSONGeometry;
  area_geom?: GeoJSONGeometry | null;
  area_total_ha?: number | null;
  crs: string;
  priority_breakdown_json: {
    formula?: string;
    priority_reason?: string;
    weights?: Record<string, number>;
    components?: Record<string, number>;
  };
  metric_values_json: Record<string, unknown>;
  evidence_json: {
    classification_title?: string;
    metric?: string;
    supporting_indices?: string[];
    first_observed_at?: string;
    last_observed_at?: string;
    baseline_period?: string;
    comparison_period?: string;
    change_value?: number;
    persistence_ratio?: number;
    priority_reason?: string;
    observation_count?: number;
    source_datasets?: string[];
    visual_evidence?: {
      baseline_scene_id?: number;
      baseline_date?: string;
      baseline_product_code?: string;
      baseline_rgb_product_id?: number | null;
      baseline_false_color_product_id?: number | null;
      baseline_ndvi_product_id?: number | null;
      comparison_scene_id?: number;
      comparison_date?: string;
      comparison_product_code?: string;
      comparison_rgb_product_id?: number | null;
      comparison_false_color_product_id?: number | null;
      comparison_ndvi_product_id?: number | null;
      temporal_change_product_id?: number | null;
      raster_wgs84_bounds?: number[] | null;
    };
    time_series?: {
      date: string;
      value: number;
      source: string;
      scene_id?: number;
      ndvi?: number;
      ndmi?: number;
      ndre?: number;
    }[];
  };
  data_quality_json: {
    level?: string;
    confidence_score?: number;
    uncertainty_level?: string;
    uncertainty_reasons?: string[];
    same_season_comparison?: boolean;
    flags?: string[];
    average_cloud_cover_percent?: number;
    observation_count?: number;
    baseline_scenes_count?: number;
    comparison_scenes_count?: number;
  };
  explanation: string;
  limitations_json: string[];
  internal_notes?: string | null;
  review_events: ReviewEvent[];
  field_visits: FieldVisit[];
}

export interface MapAreaItem {
  id: number;
  project_id: number;
  project_name: string;
  name: string;
  area_ha: number;
  crs: string;
  is_official_boundary: boolean;
  is_demo: boolean;
  geom: GeoJSONGeometry;
}

export interface MapSamplePlotItem {
  id: number;
  project_id: number;
  plot_code: string;
  species: string;
  elevation_m?: number | null;
  observed_at?: string | null;
  latest_canopy_condition?: string | null;
  latest_severity?: string | null;
  is_demo: boolean;
  geom: GeoJSONGeometry;
}

export interface MapAnomalyItem {
  id: number;
  code: string;
  analysis_run_id: number;
  project_id: number;
  area_id: number;
  area_name: string;
  location_title: string;
  area_ha: number;
  metric: string;
  baseline_value: number;
  comparison_value: number;
  change_value: number;
  priority_score: number;
  priority_label: string;
  data_quality: string;
  status: AnomalyStatus;
  method_version: string;
  explanation: string;
  limitations: string[];
  is_demo: boolean;
  created_at: string;
  geom: GeoJSONGeometry;
}

export interface MapAnalysisLayerItem {
  id: number;
  analysis_run_id: number;
  analysis_code: string;
  name: string;
  layer_type: string;
  crs: string;
  geojson_json?: Record<string, unknown> | null;
}

export interface MapLayersResponse {
  has_demo_data: boolean;
  areas: MapAreaItem[];
  sample_plots: MapSamplePlotItem[];
  anomalies: MapAnomalyItem[];
  analysis_layers: MapAnalysisLayerItem[];
}

export interface RecentActivityItem {
  id: number;
  actor_username?: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  timestamp: string;
  details_json: Record<string, unknown>;
}

export interface DashboardSummary {
  projects_count: number;
  areas_count: number;
  datasets_count: number;
  anomalies_count: number;
  pending_review_count: number;
  field_visits_count: number;
  has_demo_data: boolean;
  status_breakdown: Record<string, number>;
  recent_activities: RecentActivityItem[];
  recent_analyses: AnalysisRun[];
  summary_areas: MapAreaItem[];
  summary_anomalies: MapAnomalyItem[];
}

export interface ReportsOverview {
  generated_at: string;
  disclaimer: string;
  project_summary: Record<string, unknown>[];
  anomalies_report: Record<string, unknown>[];
  review_status_report: Record<string, unknown>[];
  field_visits_report: Record<string, unknown>[];
}

export interface AuditLogItem {
  id: number;
  actor_id?: number | null;
  actor_username?: string | null;
  action: string;
  entity_type: string;
  entity_id: string;
  details_json: Record<string, unknown>;
  ip_address?: string | null;
  timestamp: string;
}

export interface ProviderStatus {
  primary_catalog: string;
  stac_url: string;
  collection: string;
  connected: boolean;
  connection_status_fa: string;
  checked_at?: string | null;
  latency_ms?: number | null;
  cdse_oidc_configured: boolean;
  cdse_s3_configured: boolean;
  open_cog_fallback_enabled: boolean;
  open_cog_stac_url: string;
  active_download_mode: string;
  notes_fa: string;
}

export interface SatelliteBandInfo {
  name: string;
  common_name: string;
  resolution_m: number;
  wavelength_nm?: number | null;
}

export interface SatelliteScene {
  id: number;
  project_id: number;
  area_id: number;
  product_id: string;
  stac_item_id: string;
  collection: string;
  data_source: string;
  platform?: string | null;
  processing_level: string;
  processing_baseline?: string | null;
  mgrs_tile?: string | null;
  acquisition_date: string;
  cloud_cover: number;
  aoi_coverage_percent: number;
  spatial_resolution_m: number;
  crs_epsg?: string | null;
  footprint_geom: GeoJSONGeometry;
  bbox_json?: number[] | null;
  bands_json: SatelliteBandInfo[];
  quality_info_json: Record<string, unknown>;
  download_status: string;
  thumbnail_url?: string | null;
  processed_products: string[];
  is_demo: boolean;
  created_at: string;
}

export interface SatelliteSearchResponse {
  area_id: number;
  area_name: string;
  catalog_source: string;
  query_summary: Record<string, unknown>;
  total_found_raw: number;
  deduplicated_count: number;
  low_coverage_filtered_count: number;
  saved_scenes_count: number;
  scenes: SatelliteScene[];
}

export interface SatelliteProcessJob {
  id: number;
  job_code: string;
  project_id: number;
  area_id: number;
  scene_ids_json: number[];
  indices_json: string[];
  params_json: Record<string, unknown>;
  algorithm_version: string;
  status: 'queued' | 'downloading' | 'processing' | 'completed' | 'failed' | 'cancelled';
  progress_percent: number;
  current_stage: string;
  result_summary_json: Record<string, unknown>;
  error_message?: string | null;
  cancel_requested: boolean;
  started_at?: string | null;
  completed_at?: string | null;
  created_at: string;
}

export interface DerivedRasterProduct {
  id: number;
  project_id: number;
  area_id: number;
  scene_id?: number | null;
  scene_product_id?: string | null;
  processing_job_id?: number | null;
  analysis_run_id?: number | null;
  product_type: 'RGB' | 'FALSE_COLOR' | 'NDVI' | 'NDMI' | 'NDRE' | 'SCL_MASK' | 'TEMPORAL_CHANGE';
  acquisition_date: string;
  comparison_date?: string | null;
  crs: string;
  wgs84_bounds_json: number[];
  width: number;
  height: number;
  resolution_m: number;
  resampling_method: string;
  valid_pixel_percent: number;
  cloud_masked_percent: number;
  nodata_percent: number;
  min_value?: number | null;
  max_value?: number | null;
  mean_value?: number | null;
  median_value?: number | null;
  std_value?: number | null;
  p10_value?: number | null;
  p25_value?: number | null;
  p75_value?: number | null;
  p90_value?: number | null;
  file_id: number;
  tile_url_template: string;
  data_source: string;
  processing_params_json: Record<string, unknown>;
  is_demo: boolean;
  created_at: string;
}

export interface PixelInspectResult {
  lon: number;
  lat: number;
  inside_aoi: boolean;
  scene_id?: number | null;
  product_id?: string | null;
  acquisition_date?: string | null;
  pixel_status: 'valid' | 'cloud_masked' | 'nodata' | 'outside_aoi' | 'no_raster';
  scl_class?: number | null;
  scl_label_fa?: string | null;
  values: Record<string, number | null | undefined>;
  comparison?: {
    compare_scene_id: number;
    compare_date: string;
    compare_pixel_status: string;
    compare_values: Record<string, number | null | undefined>;
    delta_after_minus_before: Record<string, number | null | undefined>;
  } | null;
}

export interface TimelineObservationPoint {
  scene_id: number;
  product_id: string;
  acquisition_date: string;
  cloud_cover_scene: number;
  aoi_coverage_percent: number;
  download_status: string;
  is_processed: boolean;
  valid_pixel_percent?: number | null;
  cloud_masked_percent?: number | null;
  ndvi_median?: number | null;
  ndvi_p25?: number | null;
  ndvi_p75?: number | null;
  ndmi_median?: number | null;
  ndmi_p25?: number | null;
  ndmi_p75?: number | null;
  ndre_median?: number | null;
  ndre_p25?: number | null;
  ndre_p75?: number | null;
  rgb_product_id?: number | null;
  false_color_product_id?: number | null;
  ndvi_product_id?: number | null;
  ndmi_product_id?: number | null;
  ndre_product_id?: number | null;
}

export interface TimelineAggregatedPeriod {
  period_key: string;
  period_label_fa: string;
  year: number;
  season: string;
  status: 'valid' | 'low_quality' | 'insufficient_data' | 'missing';
  valid_observations_count: number;
  total_discovered_scenes: number;
  mean_cloud_cover?: number | null;
  mean_valid_pixel_percent?: number | null;
  ndvi_median?: number | null;
  ndmi_median?: number | null;
  ndre_median?: number | null;
  baseline_ndvi?: number | null;
  baseline_ndmi?: number | null;
  baseline_ndre?: number | null;
  delta_ndvi?: number | null;
  delta_ndmi?: number | null;
  delta_ndre?: number | null;
  value_type_fa?: string;
  representative_scene_id?: number | null;
  observation_dates?: string[];
  scene_product_ids?: string[];
  quality_note_fa: string;
}

export interface AreaTimelineResponse {
  area_id: number;
  area_name: string;
  project_id: number;
  project_name: string;
  area_ha: number;
  is_demo: boolean;
  monitoring_start_date?: string | null;
  date_from: string;
  date_to: string;
  season_filter: string;
  baseline_years: number[];
  baseline_summary: Record<string, number | null>;
  has_ndre_data: boolean;
  total_discovered_scenes: number;
  total_processed_scenes: number;
  observations: TimelineObservationPoint[];
  aggregated_periods: TimelineAggregatedPeriod[];
  data_availability_message?: string | null;
}
