import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { GeoJSON, MapContainer, Marker } from 'react-leaflet';
import {
  AlertTriangle,
  ArrowLeftRight,
  ChevronDown,
  ChevronUp,
  ClipboardPlus,
  Eye,
  Focus,
  Layers,
  LineChart,
  Loader2,
  Maximize2,
  PenTool,
  RotateCcw,
  Satellite,
  ScanSearch,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { apiRequest, getStoredToken } from '../../services/apiClient';
import type {
  AnalysisRun,
  Area,
  DerivedRasterProduct,
  GeoJSONGeometry,
  MapAnomalyItem,
  MapAreaItem,
  MapLayersResponse,
  MapSamplePlotItem,
  PixelInspectResult,
  Project,
  SatelliteScene,
} from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  DetailsDisclosure,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  PriorityBadge,
  SuccessBanner,
  WorkflowStatusBadge,
} from '../../components/ui/StateViews';
import {
  BasemapStyle,
  BaseTileLayer,
  ClippedRasterTileLayer,
  createPlotDivIcon,
  DEFAULT_ZAGROS_CENTER,
  FitToGeometries,
  MapClickPicker,
  PolygonDrawLayer,
  RasterOverlayTileLayer,
} from '../../components/map/LeafletHelpers';
import {
  CANOPY_CONDITION_LABELS,
  formatChangePercentOrDelta,
  formatJalaliDate,
  METRIC_CHANGE_TYPE_LABELS,
  RASTER_PRODUCT_LABELS,
  WORKFLOW_STATUS_LABELS,
} from '../../utils/labels';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

type ActiveRasterKind = 'NONE' | 'RGB' | 'FALSE_COLOR' | 'NDVI' | 'NDMI' | 'NDRE' | 'TEMPORAL_CHANGE';

type SelectedFeature =
  | { kind: 'anomaly'; item: MapAnomalyItem }
  | { kind: 'area'; item: MapAreaItem }
  | { kind: 'plot'; item: MapSamplePlotItem }
  | { kind: 'pixel'; item: PixelInspectResult }
  | null;

export const MonitoringMapPage: React.FC = () => {
  const { canManageData, canReviewAnomalies } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const [selectedAreaId, setSelectedAreaId] = useState<string>(searchParams.get('areaId') || '');
  const [statusFilter, setStatusFilter] = useState<string>('');
  const [showAreas, setShowAreas] = useState(true);
  const [showPlots, setShowPlots] = useState(true);
  const [showAnomalies, setShowAnomalies] = useState(true);
  const [basemapStyle, setBasemapStyle] = useState<BasemapStyle>('osm');
  const [legendOpen, setLegendOpen] = useState<boolean>(false);

  const [selectedSceneId, setSelectedSceneId] = useState<string>(searchParams.get('sceneId') || '');
  const [activeRasterLayer, setActiveRasterLayer] = useState<ActiveRasterKind>('RGB');
  const [rasterOpacity, setRasterOpacity] = useState<number>(0.94);

  // Two-date comparison mode
  const [compareMode, setCompareMode] = useState<boolean>(false);
  const [beforeSceneId, setBeforeSceneId] = useState<string>('');
  const [afterSceneId, setAfterSceneId] = useState<string>('');
  const [compareLayerType, setCompareLayerType] = useState<'RGB' | 'FALSE_COLOR' | 'NDVI' | 'NDMI' | 'NDRE'>('RGB');
  const [splitPercent, setSplitPercent] = useState<number>(50);

  // Tile health tracking
  const [baseTileWarning, setBaseTileWarning] = useState<boolean>(false);
  const [rasterTileWarning, setRasterTileWarning] = useState<boolean>(false);

  // Optional pixel inspection
  const [pixelInspectEnabled, setPixelInspectEnabled] = useState<boolean>(false);
  const [pixelLoading, setPixelLoading] = useState<boolean>(false);

  // Study Area (AOI) creation
  const [drawPanelOpen, setDrawPanelOpen] = useState<boolean>(searchParams.get('drawAoi') === '1');
  const [drawVertices, setDrawVertices] = useState<[number, number][]>([]);
  const [importedGeoJsonGeom, setImportedGeoJsonGeom] = useState<GeoJSONGeometry | null>(null);
  const [newAoiProjectId, setNewAoiProjectId] = useState<string>('');
  const [newAoiName, setNewAoiName] = useState<string>('');
  const [newAoiDesc, setNewAoiDesc] = useState<string>('');
  const [aoiFeedback, setAoiFeedback] = useState<string | null>(null);
  const [aoiError, setAoiError] = useState<string | null>(null);

  const [selected, setSelected] = useState<SelectedFeature>(null);
  const [focusGeom, setFocusGeom] = useState<GeoJSONGeometry | null>(null);
  const [fitNonce, setFitNonce] = useState<number>(0);

  const token = getStoredToken() || '';

  const projectsQuery = useQuery({
    queryKey: ['projects-list'],
    queryFn: () => apiRequest<Project[]>('/projects'),
  });

  useEffect(() => {
    if (!newAoiProjectId && projectsQuery.data && projectsQuery.data.length > 0) {
      setNewAoiProjectId(String(projectsQuery.data[0].id));
    }
  }, [projectsQuery.data, newAoiProjectId]);

  const queryParams = useMemo(() => {
    const sp = new URLSearchParams();
    if (selectedAreaId) sp.set('area_id', selectedAreaId);
    if (statusFilter) sp.set('status', statusFilter);
    return sp.toString();
  }, [selectedAreaId, statusFilter]);

  const mapQuery = useQuery({
    queryKey: ['map-layers', queryParams],
    queryFn: () => apiRequest<MapLayersResponse>(`/map/layers${queryParams ? `?${queryParams}` : ''}`),
  });

  const allAreasQuery = useQuery({
    queryKey: ['all-areas'],
    queryFn: () => apiRequest<Area[]>('/projects/areas/all'),
  });

  useEffect(() => {
    const list = allAreasQuery.data || [];
    if (!selectedAreaId && list.length > 0) {
      const withRasters = list.find((a) => (a.processed_scenes_count || 0) > 0) || list[0];
      setSelectedAreaId(String(withRasters.id));
    }
  }, [allAreasQuery.data, selectedAreaId]);

  // Pre-select anomaly from URL query param `?anomalyId=...` if provided
  useEffect(() => {
    const urlAnomId = searchParams.get('anomalyId');
    if (!urlAnomId || !mapQuery.data) return;
    const found = mapQuery.data.anomalies.find((a) => String(a.id) === urlAnomId);
    if (found && (selected?.kind !== 'anomaly' || selected.item.id !== found.id)) {
      setSelected({ kind: 'anomaly', item: found });
      setFocusGeom(found.geom);
      setFitNonce((n) => n + 1);
    }
  }, [searchParams, mapQuery.data]);

  const processedScenesQuery = useQuery({
    queryKey: ['area-processed-scenes', selectedAreaId],
    queryFn: () =>
      apiRequest<SatelliteScene[]>(`/satellite/scenes?area_id=${selectedAreaId}&download_status=processed`),
    enabled: Boolean(selectedAreaId),
  });

  const rasterProductsQuery = useQuery({
    queryKey: ['area-raster-products', selectedAreaId],
    queryFn: () => apiRequest<DerivedRasterProduct[]>(`/satellite/products?area_id=${selectedAreaId}`),
    enabled: Boolean(selectedAreaId),
  });

  const processedScenes = processedScenesQuery.data || [];
  const rasterProducts = rasterProductsQuery.data || [];

  useEffect(() => {
    if (processedScenes.length === 0) {
      setSelectedSceneId('');
      setBeforeSceneId('');
      setAfterSceneId('');
      return;
    }
    if (!selectedSceneId || !processedScenes.some((s) => String(s.id) === selectedSceneId)) {
      setSelectedSceneId(String(processedScenes[0].id));
    }
    if (processedScenes.length >= 2) {
      if (!afterSceneId || !processedScenes.some((s) => String(s.id) === afterSceneId)) {
        setAfterSceneId(String(processedScenes[0].id));
      }
      if (!beforeSceneId || !processedScenes.some((s) => String(s.id) === beforeSceneId)) {
        setBeforeSceneId(String(processedScenes[processedScenes.length - 1].id));
      }
    } else if (processedScenes.length === 1) {
      setBeforeSceneId(String(processedScenes[0].id));
      setAfterSceneId(String(processedScenes[0].id));
    }
  }, [processedScenes, selectedSceneId, beforeSceneId, afterSceneId]);

  const productsBySceneAndType = useMemo(() => {
    const map = new Map<string, DerivedRasterProduct>();
    for (const p of rasterProducts) {
      if (p.scene_id != null && p.product_type !== 'TEMPORAL_CHANGE') {
        map.set(`${p.scene_id}:${p.product_type}`, p);
      }
    }
    return map;
  }, [rasterProducts]);

  const latestPersistedChangeProduct = useMemo(
    () => rasterProducts.find((p) => p.product_type === 'TEMPORAL_CHANGE') || null,
    [rasterProducts],
  );

  const activeSingleRasterInfo = useMemo((): {
    url: string | null;
    bounds?: number[] | null;
    missingReason: string | null;
  } => {
    if (!selectedAreaId || activeRasterLayer === 'NONE' || compareMode) {
      return { url: null, bounds: null, missingReason: null };
    }
    if (processedScenes.length === 0) {
      return { url: null, bounds: null, missingReason: null };
    }

    if (activeRasterLayer === 'TEMPORAL_CHANGE') {
      if (beforeSceneId && afterSceneId && beforeSceneId !== afterSceneId) {
        const bProd =
          productsBySceneAndType.get(`${beforeSceneId}:NDVI`) ||
          productsBySceneAndType.get(`${beforeSceneId}:NDMI`);
        const aProd =
          productsBySceneAndType.get(`${afterSceneId}:NDVI`) ||
          productsBySceneAndType.get(`${afterSceneId}:NDMI`);
        if (bProd && aProd && bProd.product_type === aProd.product_type) {
          return {
            url: `${API_BASE}/rasters/change-tiles/${bProd.id}/${aProd.id}/{z}/{x}/{y}.png?token=${encodeURIComponent(token)}`,
            bounds: aProd.wgs84_bounds_json || bProd.wgs84_bounds_json,
            missingReason: null,
          };
        }
      }
      if (latestPersistedChangeProduct) {
        return {
          url: `${API_BASE}/rasters/${latestPersistedChangeProduct.id}/tiles/{z}/{x}/{y}.png?token=${encodeURIComponent(token)}`,
          bounds: latestPersistedChangeProduct.wgs84_bounds_json,
          missingReason: null,
        };
      }
      return {
        url: null,
        bounds: null,
        missingReason: 'کاشی لایه تغییرات زمانی برای این محدوده موجود نیست (حداقل دو تاریخ پردازش‌شده نیاز است).',
      };
    }

    if (!selectedSceneId) {
      return { url: null, bounds: null, missingReason: null };
    }
    if (rasterProductsQuery.isLoading) {
      return { url: null, bounds: null, missingReason: null };
    }
    const prod = productsBySceneAndType.get(`${selectedSceneId}:${activeRasterLayer}`);
    if (!prod) {
      return {
        url: null,
        bounds: null,
        missingReason: `کاشی لایه «${RASTER_PRODUCT_LABELS[activeRasterLayer] || activeRasterLayer}» برای تاریخ انتخابی تولید نشده است.`,
      };
    }
    return {
      url: `${API_BASE}/rasters/${prod.id}/tiles/{z}/{x}/{y}.png?token=${encodeURIComponent(token)}`,
      bounds: prod.wgs84_bounds_json,
      missingReason: null,
    };
  }, [
    selectedAreaId,
    activeRasterLayer,
    compareMode,
    processedScenes.length,
    selectedSceneId,
    beforeSceneId,
    afterSceneId,
    productsBySceneAndType,
    latestPersistedChangeProduct,
    rasterProductsQuery.isLoading,
    token,
  ]);

  const beforeProduct = useMemo(
    () => (compareMode && beforeSceneId ? productsBySceneAndType.get(`${beforeSceneId}:${compareLayerType}`) || null : null),
    [compareMode, beforeSceneId, compareLayerType, productsBySceneAndType],
  );
  const afterProduct = useMemo(
    () => (compareMode && afterSceneId ? productsBySceneAndType.get(`${afterSceneId}:${compareLayerType}`) || null : null),
    [compareMode, afterSceneId, compareLayerType, productsBySceneAndType],
  );

  const beforeTileUrl = beforeProduct
    ? `${API_BASE}/rasters/${beforeProduct.id}/tiles/{z}/{x}/{y}.png?token=${encodeURIComponent(token)}`
    : null;
  const afterTileUrl = afterProduct
    ? `${API_BASE}/rasters/${afterProduct.id}/tiles/{z}/{x}/{y}.png?token=${encodeURIComponent(token)}`
    : null;

  useEffect(() => {
    setRasterTileWarning(false);
  }, [activeSingleRasterInfo.url, beforeTileUrl, afterTileUrl]);

  const autoDetectMutation = useMutation({
    mutationFn: async () => {
      if (!selectedAreaId) throw new Error('ابتدا یک محدوده جنگلی را انتخاب کنید.');
      return apiRequest<AnalysisRun>(`/analyses/areas/${selectedAreaId}/auto-detect`, {
        method: 'POST',
      });
    },
    onSuccess: (run) => {
      const cnt = Number(run.summary_json?.detected_anomalies_count ?? 0);
      setAoiError(null);
      setAoiFeedback(
        cnt > 0
          ? `تحلیل چندشاخصی تصاویر (NDVI، NDMI، NDRE) انجام شد و ${cnt.toLocaleString('fa-IR')} پهنه مشکوک روی نقشه ترسیم گردید.`
          : 'تحلیل تصاویر ماهواره‌ای محدوده انجام شد و هیچ پهنه مشکوکی با افت معنادار پوشش گیاهی مشاهده نگردید.',
      );
      void queryClient.invalidateQueries({ queryKey: ['map-layers'] });
      void queryClient.invalidateQueries({ queryKey: ['area-raster-products'] });
      void queryClient.invalidateQueries({ queryKey: ['anomalies-paginated'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] });
    },
    onError: (err) => {
      setAoiError(err instanceof Error ? err.message : 'خطا در اجرای شناسایی پهنه‌های مشکوک');
    },
  });

  const saveAoiMutation = useMutation({
    mutationFn: async () => {
      if (!newAoiName.trim()) throw new Error('نام محدوده جنگلی را وارد کنید.');
      let targetProjectId = Number(newAoiProjectId);
      if (!targetProjectId) {
        const createdProj = await apiRequest<Project>('/projects', {
          method: 'POST',
          body: JSON.stringify({
            name: 'برنامه پایش جنگل‌های بلوط زاگرس',
            status: 'active',
            is_demo: false,
          }),
        });
        targetProjectId = createdProj.id;
      }

      let geomPayload: unknown = importedGeoJsonGeom;
      if (!geomPayload) {
        if (drawVertices.length < 3) {
          throw new Error('حداقل ۳ نقطه روی نقشه مشخص کنید یا فایل محدوده را انتخاب نمایید.');
        }
        geomPayload = {
          type: 'Polygon',
          coordinates: [[...drawVertices, drawVertices[0]]],
        };
      }

      return apiRequest<Area>(`/projects/${targetProjectId}/areas`, {
        method: 'POST',
        body: JSON.stringify({
          name: newAoiName.trim(),
          description: newAoiDesc.trim() || undefined,
          monitoring_start_date: '2018-01-01',
          geom: geomPayload,
          crs: 'EPSG:4326',
          is_demo: false,
        }),
      });
    },
    onSuccess: (savedArea) => {
      setAoiError(null);
      setAoiFeedback(
        `محدوده جنگلی «${savedArea.name}» (${savedArea.area_ha.toLocaleString('fa-IR')} هکتار) ثبت شد.`,
      );
      setDrawPanelOpen(false);
      setDrawVertices([]);
      setImportedGeoJsonGeom(null);
      setNewAoiName('');
      setNewAoiDesc('');
      setSelectedAreaId(String(savedArea.id));
      setFocusGeom(null);
      setFitNonce((n) => n + 1);
      setSearchParams({ areaId: String(savedArea.id) });
      void queryClient.invalidateQueries({ queryKey: ['all-areas'] });
      void queryClient.invalidateQueries({ queryKey: ['map-layers'] });
      void queryClient.invalidateQueries({ queryKey: ['projects-list'] });
    },
    onError: (err) => {
      setAoiError(err instanceof Error ? err.message : 'خطا در ذخیره محدوده');
    },
  });

  const handleGeoJsonFileImport = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      let geom = parsed;
      if (parsed.type === 'Feature' && parsed.geometry) {
        geom = parsed.geometry;
      } else if (
        parsed.type === 'FeatureCollection' &&
        Array.isArray(parsed.features) &&
        parsed.features[0]?.geometry
      ) {
        geom = parsed.features[0].geometry;
      }
      if (!geom || !['Polygon', 'MultiPolygon'].includes(geom.type)) {
        throw new Error('فایل انتخاب‌شده باید حاوی مرز چندضلعی محدوده باشد.');
      }
      setImportedGeoJsonGeom(geom as GeoJSONGeometry);
      setFocusGeom(geom as GeoJSONGeometry);
      setFitNonce((n) => n + 1);
      setDrawVertices([]);
      if (!newAoiName.trim()) {
        setNewAoiName(file.name.replace(/\.(geojson|json)$/i, ''));
      }
      setAoiError(null);
    } catch (err) {
      setAoiError(err instanceof Error ? err.message : 'فایل انتخاب‌شده معتبر نیست.');
    }
  };

  const handlePixelClick = async (lon: number, lat: number) => {
    if (drawPanelOpen || !pixelInspectEnabled || !selectedAreaId) return;
    setPixelLoading(true);
    try {
      const sp = new URLSearchParams({
        area_id: selectedAreaId,
        lon: String(lon),
        lat: String(lat),
      });
      if (compareMode && beforeSceneId && afterSceneId) {
        sp.set('scene_id', beforeSceneId);
        sp.set('compare_scene_id', afterSceneId);
      } else if (selectedSceneId) {
        sp.set('scene_id', selectedSceneId);
      }
      const res = await apiRequest<PixelInspectResult>(`/rasters/inspect-pixel?${sp.toString()}`);
      if (res.inside_aoi) {
        setSelected({ kind: 'pixel', item: res });
      }
    } catch {
      // Ignore transient click errors
    } finally {
      setPixelLoading(false);
    }
  };

  if (mapQuery.isLoading) return <LoadingState message="در حال بارگذاری نقشه پایش..." />;
  if (mapQuery.isError || !mapQuery.data) {
    return (
      <ErrorState
        message={mapQuery.error instanceof Error ? mapQuery.error.message : 'خطا در دریافت اطلاعات نقشه'}
        onRetry={() => void mapQuery.refetch()}
      />
    );
  }

  const mapData = mapQuery.data;
  const areasList = allAreasQuery.data || [];
  const activeAreaSummary =
    areasList.find((a) => String(a.id) === selectedAreaId) ||
    (mapData.areas.length === 1 ? areasList.find((a) => a.id === mapData.areas[0].id) : null) ||
    null;

  // Fit primarily to Study Areas (AOIs) so the forest boundary fills the GIS canvas cleanly
  const primaryAreaGeoms: GeoJSONGeometry[] =
    mapData.areas.length > 0
      ? mapData.areas.map((a) => a.geom)
      : mapData.anomalies.map((an) => an.geom);

  const fitKey = `area-${selectedAreaId || 'all'}-areas-${mapData.areas.length}-nonce-${fitNonce}`;

  const activeSceneObj = processedScenes.find((s) => String(s.id) === selectedSceneId) || null;
  const beforeSceneObj = processedScenes.find((s) => String(s.id) === beforeSceneId) || null;
  const afterSceneObj = processedScenes.find((s) => String(s.id) === afterSceneId) || null;

  const highPriorityAnomaliesCount = mapData.anomalies.filter((a) => a.priority_score >= 0.7).length;
  const activeLegendMetric = compareMode ? compareLayerType : activeRasterLayer;

  const tileAlertMessage =
    activeSingleRasterInfo.missingReason ||
    (compareMode && (!beforeTileUrl || !afterTileUrl)
      ? 'کاشی لایه انتخاب‌شده برای یکی از دو تاریخ مورد مقایسه موجود نیست.'
      : null) ||
    (rasterTileWarning
      ? 'برخی کاشی‌های لایه ماهواره‌ای در این بزرگ‌نمایی بارگذاری نشدند.'
      : null) ||
    (baseTileWarning
      ? 'برخی کاشی‌های نقشه پایه به دلیل محدودیت شبکه در این بزرگ‌نمایی در دسترس نیستند.'
      : null);

  return (
    <div className="space-y-4">
      <PageHeader
        title="نقشه پایش"
        subtitle="مشاهده تصاویر واقعی ماهواره‌ای، لایه‌های شاخص پوشش گیاهی و بررسی پهنه‌های مشکوک"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canManageData && (
              <button
                type="button"
                onClick={() => {
                  setDrawPanelOpen(!drawPanelOpen);
                  setAoiError(null);
                }}
                className={`inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold rounded-lg border transition-colors ${
                  drawPanelOpen
                    ? 'bg-forest-800 text-white border-forest-800'
                    : 'bg-white text-stone-800 border-stone-300 hover:bg-stone-50'
                }`}
              >
                <PenTool className="w-3.5 h-3.5" />
                <span>{drawPanelOpen ? 'بستن رسم محدوده' : 'ثبت محدوده جدید'}</span>
              </button>
            )}
            {selectedAreaId && (
              <>
                <Link
                  to={`/satellite?areaId=${selectedAreaId}`}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white hover:bg-stone-50 text-stone-800 font-semibold rounded-lg"
                >
                  <Satellite className="w-3.5 h-3.5 text-forest-700" />
                  <span>دریافت تصاویر جدید</span>
                </Link>
                <Link
                  to={`/timeline?areaId=${selectedAreaId}`}
                  className="inline-flex items-center gap-1.5 px-4 py-2 text-xs bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg"
                >
                  <LineChart className="w-3.5 h-3.5" />
                  <span>تحلیل زمانی محدوده</span>
                </Link>
              </>
            )}
          </div>
        }
      />

      {aoiFeedback && <SuccessBanner message={aoiFeedback} onClose={() => setAoiFeedback(null)} />}

      {/* Study Area Creation Drawer */}
      {drawPanelOpen && canManageData && (
        <div className="bg-white border border-forest-300 rounded-xl p-4 space-y-3.5 text-sm shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-stone-200">
            <div>
              <h3 className="font-bold text-stone-900">ثبت محدوده جنگلی جدید</h3>
              <p className="text-xs text-stone-600 mt-0.5">
                گوشه‌های محدوده را روی نقشه کلیک کنید (حداقل ۳ نقطه) یا فایل مرز محدوده را بارگذاری نمایید.
              </p>
            </div>
            <div className="flex items-center gap-2 text-xs">
              <label className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-stone-50 border border-stone-300 text-stone-800 rounded-lg cursor-pointer hover:bg-stone-100 font-semibold">
                <Upload className="w-3.5 h-3.5" />
                <span>انتخاب فایل GeoJSON</span>
                <input
                  type="file"
                  accept=".geojson,.json,application/geo+json,application/json"
                  onChange={(e) => void handleGeoJsonFileImport(e)}
                  className="hidden"
                />
              </label>
              {drawVertices.length > 0 && (
                <button
                  type="button"
                  onClick={() => setDrawVertices((prev) => prev.slice(0, -1))}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 border border-stone-300 rounded-lg"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span>حذف آخرین نقطه</span>
                </button>
              )}
              {(drawVertices.length > 0 || importedGeoJsonGeom) && (
                <button
                  type="button"
                  onClick={() => {
                    setDrawVertices([]);
                    setImportedGeoJsonGeom(null);
                  }}
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 border border-rose-300 text-rose-700 rounded-lg"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>پاک‌کردن</span>
                </button>
              )}
            </div>
          </div>

          {aoiError && (
            <div className="p-2.5 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg text-xs">{aoiError}</div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div>
              <label className="block font-semibold text-stone-700 mb-1">نام محدوده جنگلی *</label>
              <input
                value={newAoiName}
                onChange={(e) => setNewAoiName(e.target.value)}
                placeholder="مثلاً: توده بلوط دامنه شمالی قلارنگ"
                className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
              />
            </div>
            <div>
              <label className="block font-semibold text-stone-700 mb-1">برنامه پایش</label>
              <select
                value={newAoiProjectId}
                onChange={(e) => setNewAoiProjectId(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
              >
                {(projectsQuery.data || []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-semibold text-stone-700 mb-1">توضیحات (اختیاری)</label>
              <input
                value={newAoiDesc}
                onChange={(e) => setNewAoiDesc(e.target.value)}
                placeholder="گونه غالب یا توضیحات محل..."
                className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
              />
            </div>
          </div>

          <div className="flex items-center justify-between pt-1 text-xs">
            <span className="text-stone-600">
              {importedGeoJsonGeom
                ? 'مرز محدوده از فایل بارگذاری شد.'
                : `نقاط انتخاب‌شده روی نقشه: ${drawVertices.length.toLocaleString('fa-IR')} نقطه`}
            </span>
            <button
              type="button"
              disabled={saveAoiMutation.isPending}
              onClick={() => saveAoiMutation.mutate()}
              className="px-4 py-2 bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg disabled:opacity-50"
            >
              {saveAoiMutation.isPending ? 'در حال ذخیره...' : 'ذخیره محدوده'}
            </button>
          </div>
        </div>
      )}

      {areasList.length === 0 && !drawPanelOpen ? (
        <EmptyState
          description="هنوز محدوده جنگلی ثبت نشده است. ابتدا یک محدوده جنگلی روی نقشه مشخص کنید."
          action={
            canManageData ? (
              <button
                type="button"
                onClick={() => setDrawPanelOpen(true)}
                className="px-4 py-2 bg-forest-800 text-white text-sm font-semibold rounded-lg"
              >
                ثبت محدوده جنگلی
              </button>
            ) : undefined
          }
        />
      ) : (
        <>
          {/* Organized 4-Control Bar: Area, Image Date, Layer/Index, Two-Date Comparison */}
          <div className="bg-white border border-stone-200 rounded-xl p-3.5 space-y-3 text-sm shadow-sm">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-3 items-end">
              <div className="lg:col-span-4">
                <label className="block text-xs font-semibold text-stone-600 mb-1">۱. محدوده جنگلی</label>
                <select
                  value={selectedAreaId}
                  onChange={(e) => {
                    const v = e.target.value;
                    setSelectedAreaId(v);
                    setSelectedSceneId('');
                    setSelected(null);
                    setFocusGeom(null);
                    setFitNonce((n) => n + 1);
                    setSearchParams(v ? { areaId: v } : {});
                  }}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white"
                >
                  <option value="">همه محدوده‌ها</option>
                  {areasList.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} ({a.area_ha.toLocaleString('fa-IR')} هکتار)
                    </option>
                  ))}
                </select>
              </div>

              <div className="lg:col-span-3">
                <label className="block text-xs font-semibold text-stone-600 mb-1">۲. تاریخ تصویر ماهواره‌ای</label>
                <select
                  value={selectedSceneId}
                  disabled={!selectedAreaId || processedScenes.length === 0 || compareMode}
                  onChange={(e) => setSelectedSceneId(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white disabled:bg-stone-100"
                >
                  {processedScenes.length === 0 ? (
                    <option value="">تصویری آماده نمایش نیست</option>
                  ) : (
                    processedScenes.map((sc) => (
                      <option key={sc.id} value={sc.id}>
                        {formatJalaliDate(sc.acquisition_date)} — ابر {sc.cloud_cover.toFixed(0)}٪
                      </option>
                    ))
                  )}
                </select>
              </div>

              <div className="lg:col-span-3">
                <label className="block text-xs font-semibold text-stone-600 mb-1">۳. نوع لایه یا شاخص</label>
                <select
                  value={activeRasterLayer}
                  disabled={compareMode}
                  onChange={(e) => setActiveRasterLayer(e.target.value as ActiveRasterKind)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white disabled:bg-stone-100"
                >
                  <option value="RGB">{RASTER_PRODUCT_LABELS.RGB}</option>
                  <option value="NDVI">{RASTER_PRODUCT_LABELS.NDVI}</option>
                  <option value="NDMI">{RASTER_PRODUCT_LABELS.NDMI}</option>
                  <option value="NDRE">{RASTER_PRODUCT_LABELS.NDRE}</option>
                  <option value="FALSE_COLOR">{RASTER_PRODUCT_LABELS.FALSE_COLOR}</option>
                  <option value="TEMPORAL_CHANGE">{RASTER_PRODUCT_LABELS.TEMPORAL_CHANGE}</option>
                  <option value="NONE">فقط نقشه پایه</option>
                </select>
              </div>

              <div className="lg:col-span-2">
                <button
                  type="button"
                  disabled={processedScenes.length < 2}
                  onClick={() => setCompareMode(!compareMode)}
                  className={`w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 text-sm rounded-lg border font-semibold transition-colors disabled:opacity-45 ${
                    compareMode
                      ? 'bg-forest-800 text-white border-forest-900'
                      : 'bg-stone-50 text-stone-800 border-stone-300 hover:bg-stone-100'
                  }`}
                >
                  <ArrowLeftRight className="w-4 h-4 shrink-0" />
                  <span>{compareMode ? 'پایان مقایسه' : 'مقایسه دو تاریخ'}</span>
                </button>
              </div>
            </div>

            {/* Two-Date Comparison Sub-bar */}
            {compareMode && processedScenes.length >= 2 && (
              <div className="p-3 bg-forest-50/70 border border-forest-200 rounded-lg grid grid-cols-1 sm:grid-cols-4 gap-3 items-center text-xs">
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">تاریخ اول (سمت چپ)</label>
                  <select
                    value={beforeSceneId}
                    onChange={(e) => setBeforeSceneId(e.target.value)}
                    className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white"
                  >
                    {processedScenes.map((sc) => (
                      <option key={sc.id} value={sc.id}>
                        {formatJalaliDate(sc.acquisition_date)} ({sc.acquisition_date.slice(0, 10)})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">تاریخ دوم (سمت راست)</label>
                  <select
                    value={afterSceneId}
                    onChange={(e) => setAfterSceneId(e.target.value)}
                    className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white"
                  >
                    {processedScenes.map((sc) => (
                      <option key={sc.id} value={sc.id}>
                        {formatJalaliDate(sc.acquisition_date)} ({sc.acquisition_date.slice(0, 10)})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">لایه مورد مقایسه</label>
                  <select
                    value={compareLayerType}
                    onChange={(e) =>
                      setCompareLayerType(e.target.value as 'RGB' | 'FALSE_COLOR' | 'NDVI' | 'NDMI' | 'NDRE')
                    }
                    className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white"
                  >
                    <option value="RGB">تصویر واقعی (RGB)</option>
                    <option value="NDVI">شاخص سبزینگی (NDVI)</option>
                    <option value="NDMI">شاخص رطوبت پوشش (NDMI)</option>
                    <option value="NDRE">شاخص شادابی برگ (NDRE)</option>
                    <option value="FALSE_COLOR">تصویر رنگ کاذب</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">
                    مرز اسلایدر مقایسه ({splitPercent.toLocaleString('fa-IR')}٪)
                  </label>
                  <input
                    type="range"
                    min="5"
                    max="95"
                    value={splitPercent}
                    onChange={(e) => setSplitPercent(Number(e.target.value))}
                    dir="ltr"
                    className="w-full accent-forest-800"
                  />
                </div>
              </div>
            )}

            {selectedAreaId && processedScenes.length === 0 && (
              <div className="px-3.5 py-2 bg-amber-50 border border-amber-200 rounded-lg text-xs text-amber-950 flex items-center justify-between">
                <span>هنوز تصویر ماهواره‌ای پردازش‌شده‌ای برای این محدوده ثبت نشده است.</span>
                <Link to={`/satellite?areaId=${selectedAreaId}`} className="font-bold text-forest-800 hover:underline">
                  جست‌وجو و دریافت تصویر ←
                </Link>
              </div>
            )}
          </div>

          {/* Concise Area & Suspected Areas Summary Strip */}
          <div className="bg-white border border-stone-200 rounded-xl px-4 py-2.5 flex flex-wrap items-center justify-between gap-3 text-xs shadow-sm">
            <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-stone-700">
              <div>
                <span className="text-stone-500">محدوده فعال: </span>
                <strong className="text-stone-900">
                  {activeAreaSummary ? activeAreaSummary.name : `${mapData.areas.length.toLocaleString('fa-IR')} محدوده`}
                </strong>
                {activeAreaSummary && (
                  <span className="text-stone-500 mr-1">
                    ({activeAreaSummary.area_ha.toLocaleString('fa-IR')} هکتار)
                  </span>
                )}
              </div>

              <span className="hidden sm:inline text-stone-300">|</span>

              <div className="flex flex-wrap items-center gap-2">
                <span className="text-stone-500">پهنه‌های مشکوک:</span>
                <strong className="text-stone-900">{mapData.anomalies.length.toLocaleString('fa-IR')} پهنه</strong>
                {highPriorityAnomaliesCount > 0 && (
                  <span className="px-2 py-0.5 rounded-md bg-rose-50 text-rose-900 border border-rose-200 font-semibold">
                    {highPriorityAnomaliesCount.toLocaleString('fa-IR')} اولویت بالا
                  </span>
                )}
                {canManageData && selectedAreaId && processedScenes.length >= 2 && (
                  <button
                    type="button"
                    disabled={autoDetectMutation.isPending}
                    onClick={() => autoDetectMutation.mutate()}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg font-semibold transition-colors disabled:opacity-50 ${
                      mapData.anomalies.length === 0
                        ? 'bg-amber-600 hover:bg-amber-700 text-white shadow-sm'
                        : 'bg-forest-50 hover:bg-forest-100 text-forest-900 border border-forest-300'
                    }`}
                  >
                    {autoDetectMutation.isPending ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <ScanSearch className="w-3.5 h-3.5" />
                    )}
                    <span>
                      {autoDetectMutation.isPending
                        ? 'در حال تحلیل شاخص‌ها...'
                        : mapData.anomalies.length === 0
                        ? 'شناسایی پهنه‌های مشکوک از تصاویر'
                        : 'به‌روزرسانی تحلیل پهنه‌ها'}
                    </span>
                  </button>
                )}
              </div>

              {!compareMode && activeSceneObj && activeRasterLayer !== 'NONE' && (
                <>
                  <span className="hidden md:inline text-stone-300">|</span>
                  <div>
                    <span className="text-stone-500">تصویر فعال: </span>
                    <strong className="text-forest-900">
                      {RASTER_PRODUCT_LABELS[activeRasterLayer] || activeRasterLayer}
                    </strong>
                    <span className="text-stone-600 mr-1">
                      ({formatJalaliDate(activeSceneObj.acquisition_date)} — ابر{' '}
                      {activeSceneObj.cloud_cover.toFixed(0)}٪)
                    </span>
                  </div>
                </>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {mapData.anomalies.length > 0 && (
                <select
                  value={selected?.kind === 'anomaly' ? String(selected.item.id) : ''}
                  onChange={(e) => {
                    const val = e.target.value;
                    if (!val) {
                      setSelected(null);
                      setFocusGeom(null);
                      setFitNonce((n) => n + 1);
                      return;
                    }
                    const found = mapData.anomalies.find((a) => String(a.id) === val);
                    if (found) {
                      setSelected({ kind: 'anomaly', item: found });
                      setFocusGeom(found.geom);
                      setFitNonce((n) => n + 1);
                    }
                  }}
                  aria-label="انتخاب سریع پهنه مشکوک"
                  className="px-2.5 py-1.5 border border-stone-300 rounded-lg bg-stone-50 hover:bg-white text-stone-800 font-medium max-w-[220px]"
                >
                  <option value="">انتخاب پهنه روی نقشه...</option>
                  {mapData.anomalies.map((an, idx) => (
                    <option key={an.id} value={an.id}>
                      {(idx + 1).toLocaleString('fa-IR')}. {an.location_title.slice(0, 34)} ({an.area_ha.toLocaleString('fa-IR')} هکتار)
                    </option>
                  ))}
                </select>
              )}

              <button
                type="button"
                onClick={() => {
                  setFocusGeom(null);
                  setFitNonce((n) => n + 1);
                }}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-stone-300 bg-white hover:bg-stone-50 text-stone-700 font-medium"
                title="تنظیم بزرگ‌نمایی روی کل محدوده جنگلی"
              >
                <Maximize2 className="w-3.5 h-3.5 text-forest-700" />
                <span>نمای کل محدوده</span>
              </button>

              <div className="inline-flex rounded-lg border border-stone-300 overflow-hidden bg-stone-50">
                {(
                  [
                    ['osm', 'نقشه پایه'],
                    ['topo', 'توپوگرافی'],
                  ] as const
                ).map(([st, lbl]) => (
                  <button
                    key={st}
                    type="button"
                    onClick={() => {
                      setBaseTileWarning(false);
                      setBasemapStyle(st);
                    }}
                    className={`px-2.5 py-1.5 font-medium transition-colors ${
                      basemapStyle === st ? 'bg-forest-800 text-white' : 'text-stone-700 hover:bg-stone-100'
                    }`}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
            </div>
          </div>

          {/* Hero GIS Map Workspace + On-Demand Selected Feature Drawer */}
          <div className="flex flex-col lg:flex-row gap-4 items-stretch">
            {/* Primary Map Canvas (takes 100% width until a feature is clicked) */}
            <div className="flex-1 min-w-0 bg-white border border-stone-200 rounded-xl overflow-hidden h-[calc(100vh-305px)] min-h-[500px] max-h-[700px] relative shadow-sm">
              <MapContainer center={DEFAULT_ZAGROS_CENTER} zoom={14} className="h-full w-full">
                <BaseTileLayer
                  style={basemapStyle}
                  showScale
                  onTileWarning={(warn) => setBaseTileWarning(warn)}
                />
                {!drawPanelOpen && (
                  <FitToGeometries
                    geometries={primaryAreaGeoms}
                    focusGeometry={importedGeoJsonGeom || focusGeom}
                    fitKey={fitKey}
                    maxZoom={15}
                    focusMaxZoom={16}
                  />
                )}

                {!compareMode && activeSingleRasterInfo.url && (
                  <RasterOverlayTileLayer
                    url={activeSingleRasterInfo.url}
                    wgs84Bounds={activeSingleRasterInfo.bounds}
                    opacity={rasterOpacity}
                    zIndex={300}
                    onTileWarning={(warn) => setRasterTileWarning(warn)}
                  />
                )}

                {compareMode && beforeTileUrl && (
                  <ClippedRasterTileLayer
                    key={`before-${beforeTileUrl}`}
                    url={beforeTileUrl}
                    wgs84Bounds={beforeProduct?.wgs84_bounds_json}
                    opacity={rasterOpacity}
                    splitPercent={splitPercent}
                    side="left"
                    zIndex={305}
                    onTileWarning={(warn) => setRasterTileWarning(warn)}
                  />
                )}
                {compareMode && afterTileUrl && (
                  <ClippedRasterTileLayer
                    key={`after-${afterTileUrl}`}
                    url={afterTileUrl}
                    wgs84Bounds={afterProduct?.wgs84_bounds_json}
                    opacity={rasterOpacity}
                    splitPercent={splitPercent}
                    side="right"
                    zIndex={310}
                    onTileWarning={(warn) => setRasterTileWarning(warn)}
                  />
                )}

                <PolygonDrawLayer
                  active={drawPanelOpen}
                  vertices={drawVertices}
                  onAddVertex={(lon, lat) => {
                    setImportedGeoJsonGeom(null);
                    setDrawVertices((prev) => [...prev, [lon, lat]]);
                  }}
                />

                {importedGeoJsonGeom && (
                  <GeoJSON
                    key={`imported-preview-${JSON.stringify(importedGeoJsonGeom).length}`}
                    data={importedGeoJsonGeom as never}
                    style={{ color: '#0284c7', weight: 3, fillColor: '#38bdf8', fillOpacity: 0.2 }}
                  />
                )}

                <MapClickPicker
                  enabled={!drawPanelOpen && pixelInspectEnabled}
                  onPickPoint={(lon, lat) => void handlePixelClick(lon, lat)}
                />

                {showAreas &&
                  mapData.areas.map((area) => {
                    const isSel = selected?.kind === 'area' && selected.item.id === area.id;
                    return (
                      <GeoJSON
                        key={`area-${area.id}-${isSel ? 'sel' : 'norm'}`}
                        data={area.geom as never}
                        style={{
                          color: isSel ? '#1d4ed8' : '#166534',
                          weight: isSel ? 3 : 2.2,
                          dashArray: '6 4',
                          fillColor: '#22c55e',
                          fillOpacity: activeSingleRasterInfo.url || compareMode ? 0.0 : 0.08,
                        }}
                        eventHandlers={{
                          click: (e) => {
                            if (pixelInspectEnabled && selectedAreaId) {
                              void handlePixelClick(
                                Number(e.latlng.lng.toFixed(6)),
                                Number(e.latlng.lat.toFixed(6)),
                              );
                            }
                          },
                        }}
                      />
                    );
                  })}

                {showAnomalies &&
                  mapData.anomalies.map((anom) => {
                    const isSel = selected?.kind === 'anomaly' && selected.item.id === anom.id;
                    const high = anom.priority_score >= 0.7;
                    return (
                      <GeoJSON
                        key={`anom-${anom.id}-${isSel ? 'sel' : 'norm'}`}
                        data={anom.geom as never}
                        style={{
                          color: isSel ? '#1e3a8a' : high ? '#be123c' : '#d97706',
                          weight: isSel ? 3.5 : 2.3,
                          fillColor: isSel ? '#2563eb' : high ? '#e11d48' : '#f59e0b',
                          fillOpacity: isSel ? 0.52 : 0.34,
                        }}
                        eventHandlers={{
                          click: (e) => {
                            e.originalEvent.stopPropagation();
                            setSelected({ kind: 'anomaly', item: anom });
                          },
                        }}
                      />
                    );
                  })}

                {showPlots &&
                  mapData.sample_plots.map((plot) => {
                    const coords = plot.geom.coordinates as [number, number];
                    const isSel = selected?.kind === 'plot' && selected.item.id === plot.id;
                    return (
                      <Marker
                        key={`plot-${plot.id}`}
                        position={[coords[1], coords[0]]}
                        icon={createPlotDivIcon(isSel)}
                        eventHandlers={{
                          click: () => setSelected({ kind: 'plot', item: plot }),
                        }}
                      />
                    );
                  })}
              </MapContainer>

              {/* Explicit Missing / Unavailable Tile Notice */}
              {tileAlertMessage && (
                <div className="absolute top-3 right-3 left-14 sm:left-auto sm:max-w-md z-[500] px-3.5 py-2 rounded-lg bg-amber-50/95 border border-amber-300 text-amber-950 text-xs shadow-sm flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0" />
                  <span>{tileAlertMessage}</span>
                </div>
              )}

              {/* Split Comparison Divider & Date Badges */}
              {compareMode && beforeSceneObj && afterSceneObj && (
                <>
                  <div
                    className="pointer-events-none absolute top-0 bottom-0 z-[490] w-0.5 bg-white shadow-[0_0_6px_rgba(0,0,0,0.75)]"
                    style={{ left: `${splitPercent}%` }}
                  />
                  <div className="pointer-events-none absolute top-3 left-14 z-[500] px-3 py-1 rounded-lg bg-stone-900/85 text-white text-xs">
                    تاریخ اول: {formatJalaliDate(beforeSceneObj.acquisition_date)}
                  </div>
                  <div className="pointer-events-none absolute top-3 right-3 z-[500] px-3 py-1 rounded-lg bg-forest-900/90 text-white text-xs">
                    تاریخ دوم: {formatJalaliDate(afterSceneObj.acquisition_date)}
                  </div>
                </>
              )}

              {/* Compact Collapsible Left Map Legend */}
              <div className="absolute bottom-8 left-3 z-[500] max-w-[235px]">
                <div className="bg-white/95 backdrop-blur-sm border border-stone-300 rounded-lg shadow-sm overflow-hidden text-xs">
                  <button
                    type="button"
                    onClick={() => setLegendOpen((v) => !v)}
                    className="w-full px-3 py-1.5 flex items-center justify-between gap-3 font-semibold text-stone-800 hover:bg-stone-50"
                  >
                    <span className="inline-flex items-center gap-1.5">
                      <Layers className="w-3.5 h-3.5 text-forest-700" />
                      <span>راهنمای نقشه</span>
                    </span>
                    {legendOpen ? (
                      <ChevronDown className="w-3.5 h-3.5 text-stone-500" />
                    ) : (
                      <ChevronUp className="w-3.5 h-3.5 text-stone-500" />
                    )}
                  </button>

                  {legendOpen && (
                    <div className="px-3 pb-2.5 pt-2 border-t border-stone-200 space-y-2 text-[11px] text-stone-700">
                      <div className="flex items-center gap-2">
                        <span className="w-4 h-2.5 rounded-sm border-2 border-dashed border-forest-700 inline-block shrink-0" />
                        <span>مرز محدوده جنگلی ({mapData.areas.length.toLocaleString('fa-IR')})</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="w-4 h-2.5 rounded-sm border-2 border-rose-700 bg-rose-500/40 inline-block shrink-0" />
                        <span>پهنه مشکوک — اولویت بالا</span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="w-4 h-2.5 rounded-sm border-2 border-amber-600 bg-amber-500/40 inline-block shrink-0" />
                        <span>پهنه مشکوک — اولویت متوسط/پایین</span>
                      </div>

                      {(activeLegendMetric === 'NDVI' || activeLegendMetric === 'NDRE') && (
                        <div className="pt-1.5 border-t border-stone-100 space-y-1">
                          <div className="font-semibold text-stone-800">طیف شاخص {activeLegendMetric}:</div>
                          <div
                            className="w-full h-2 rounded border border-stone-300"
                            style={{
                              background:
                                'linear-gradient(to left, #064e3b, #15803d, #a3d235, #eab308, #a16207)',
                            }}
                          />
                          <div className="flex justify-between text-[10px] text-stone-500">
                            <span>پوشش متراکم</span>
                            <span>سبزینگی کم</span>
                          </div>
                        </div>
                      )}

                      {activeLegendMetric === 'NDMI' && (
                        <div className="pt-1.5 border-t border-stone-100 space-y-1">
                          <div className="font-semibold text-stone-800">طیف رطوبت پوشش (NDMI):</div>
                          <div
                            className="w-full h-2 rounded border border-stone-300"
                            style={{
                              background:
                                'linear-gradient(to left, #1d4ed8, #14b8a6, #ecfccb, #eab308, #9a3412)',
                            }}
                          />
                          <div className="flex justify-between text-[10px] text-stone-500">
                            <span>مرطوب</span>
                            <span>خشک</span>
                          </div>
                        </div>
                      )}

                      {activeLegendMetric === 'TEMPORAL_CHANGE' && (
                        <div className="pt-1.5 border-t border-stone-100 space-y-1">
                          <div className="font-semibold text-stone-800">نقشه تغییرات شاخص:</div>
                          <div
                            className="w-full h-2 rounded border border-stone-300"
                            style={{
                              background: 'linear-gradient(to left, #047857, #e5e7eb, #e11d48, #881337)',
                            }}
                          />
                          <div className="flex justify-between text-[10px] text-stone-500">
                            <span>افزایش پوشش</span>
                            <span>کاهش شدید</span>
                          </div>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              </div>

              {/* Active Layer Pill (Bottom-Right) */}
              {!compareMode && activeSceneObj && activeRasterLayer !== 'NONE' && (
                <div className="pointer-events-none absolute bottom-3 right-3 z-[500] px-3 py-1.5 rounded-lg bg-stone-900/80 text-white text-xs">
                  {RASTER_PRODUCT_LABELS[activeRasterLayer] || activeRasterLayer} —{' '}
                  {formatJalaliDate(activeSceneObj.acquisition_date)}
                </div>
              )}
            </div>

            {/* Contextual Feature Panel — ONLY opens when a suspected area / pixel / plot is selected */}
            {(selected || pixelLoading) && (
              <aside className="w-full lg:w-88 xl:w-96 shrink-0 bg-white border border-stone-200 rounded-xl p-4 sm:p-5 flex flex-col justify-between text-sm shadow-sm">
                {pixelLoading ? (
                  <div className="my-auto text-center py-12 text-stone-500">در حال خواندن مقادیر نقطه انتخابی...</div>
                ) : selected?.kind === 'anomaly' ? (
                  <div className="space-y-4">
                    <div className="flex items-start justify-between gap-2 pb-3 border-b border-stone-200">
                      <div>
                        <span className="text-xs text-amber-800 font-semibold">پنل اطلاعات پهنه مشکوک</span>
                        <h3 className="text-base font-bold text-stone-900 mt-1 leading-snug">
                          {selected.item.location_title}
                        </h3>
                        <p className="text-xs text-stone-500 mt-0.5">{selected.item.area_name}</p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setSelected(null);
                          setFocusGeom(null);
                        }}
                        aria-label="بستن پنل پهنه"
                        className="p-1.5 rounded-lg text-stone-500 hover:bg-stone-100 hover:text-stone-800"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <PriorityBadge score={selected.item.priority_score} />
                      <WorkflowStatusBadge status={selected.item.status} />
                    </div>

                    <div className="grid grid-cols-2 gap-2.5 bg-stone-50 p-3 rounded-lg border border-stone-200 text-xs">
                      <div>
                        <span className="text-stone-500 block">نوع تغییر</span>
                        <strong className="text-stone-900 mt-0.5 block">
                          {METRIC_CHANGE_TYPE_LABELS[selected.item.metric] || selected.item.metric}
                        </strong>
                      </div>
                      <div>
                        <span className="text-stone-500 block">میزان تغییر</span>
                        <strong className="text-rose-800 ltr-num mt-0.5 block text-sm">
                          {formatChangePercentOrDelta(selected.item.change_value, selected.item.baseline_value)}
                        </strong>
                      </div>
                      <div>
                        <span className="text-stone-500 block">مقدار مبنا ← دوره جدید</span>
                        <strong className="text-stone-900 ltr-num font-mono mt-0.5 block">
                          {selected.item.baseline_value.toFixed(2)} → {selected.item.comparison_value.toFixed(2)}
                        </strong>
                      </div>
                      <div>
                        <span className="text-stone-500 block">مساحت پهنه</span>
                        <strong className="text-stone-900 mt-0.5 block">
                          {selected.item.area_ha.toLocaleString('fa-IR')} هکتار
                        </strong>
                      </div>
                      <div className="col-span-2 pt-1 border-t border-stone-200/80 flex items-center justify-between">
                        <span className="text-stone-500">تاریخ شناسایی:</span>
                        <strong className="text-stone-800">{formatJalaliDate(selected.item.created_at)}</strong>
                      </div>
                    </div>

                    <div className="space-y-2 pt-1">
                      <button
                        type="button"
                        onClick={() => {
                          setFocusGeom(selected.item.geom);
                          setFitNonce((n) => n + 1);
                        }}
                        className="w-full inline-flex items-center justify-center gap-1.5 py-2 px-3 bg-stone-50 hover:bg-stone-100 text-stone-800 border border-stone-300 text-xs font-semibold rounded-lg"
                      >
                        <Focus className="w-3.5 h-3.5 text-forest-700" />
                        <span>تمرکز و بزرگ‌نمایی روی این پهنه</span>
                      </button>

                      <Link
                        to={`/anomalies/${selected.item.id}`}
                        className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 bg-forest-800 hover:bg-forest-900 text-white text-xs font-semibold rounded-lg"
                      >
                        <Eye className="w-4 h-4" />
                        <span>مشاهده شواهد و ثبت نظر کارشناس</span>
                      </Link>

                      {canReviewAnomalies && (
                        <Link
                          to={`/visits?anomalyId=${selected.item.id}`}
                          className="w-full inline-flex items-center justify-center gap-1.5 py-2 px-3 bg-white hover:bg-stone-50 text-forest-900 border border-forest-300 text-xs font-semibold rounded-lg"
                        >
                          <ClipboardPlus className="w-3.5 h-3.5" />
                          <span>ارجاع / ثبت بازدید میدانی</span>
                        </Link>
                      )}
                    </div>
                  </div>
                ) : selected?.kind === 'pixel' ? (
                  <div className="space-y-3 text-xs">
                    <div className="flex items-start justify-between pb-2.5 border-b border-stone-200">
                      <div>
                        <span className="text-forest-700 font-semibold block">مقادیر نقطه انتخاب‌شده روی تصویر</span>
                        <div className="ltr-num font-mono font-bold text-stone-900 mt-1">
                          {selected.item.lat.toFixed(5)}, {selected.item.lon.toFixed(5)}
                        </div>
                        {selected.item.acquisition_date && (
                          <div className="text-stone-500 mt-0.5">
                            تاریخ تصویر: {formatJalaliDate(selected.item.acquisition_date)}
                          </div>
                        )}
                      </div>
                      <button
                        type="button"
                        onClick={() => setSelected(null)}
                        aria-label="بستن"
                        className="p-1 text-stone-500 hover:bg-stone-100 rounded"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                    <div className="grid grid-cols-3 gap-2">
                      {(['NDVI', 'NDMI', 'NDRE'] as const).map((k) => {
                        const v = selected.item.values[k];
                        return (
                          <div key={k} className="p-2.5 rounded-lg border border-stone-200 bg-stone-50 text-center">
                            <span className="text-stone-500 block ltr-num font-mono">{k}</span>
                            <strong className="text-sm font-bold text-stone-900 ltr-num font-mono">
                              {v != null ? v.toFixed(3) : '—'}
                            </strong>
                          </div>
                        );
                      })}
                    </div>
                    {selected.item.scl_label_fa && (
                      <div className="p-2.5 rounded-lg bg-stone-50 border border-stone-200 text-stone-700">
                        وضعیت پوشش نقطه: <strong>{selected.item.scl_label_fa}</strong>
                      </div>
                    )}
                  </div>
                ) : selected?.kind === 'plot' ? (
                  <div className="space-y-2.5 text-xs">
                    <div className="flex items-center justify-between pb-2 border-b border-stone-200">
                      <h3 className="text-sm font-bold text-stone-900">قطعه نمونه زمینی {selected.item.plot_code}</h3>
                      <button
                        type="button"
                        onClick={() => setSelected(null)}
                        className="p-1 text-stone-500 hover:bg-stone-100 rounded"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                    <div>گونه: {selected.item.species}</div>
                    <div>
                      وضعیت تاج:{' '}
                      {selected.item.latest_canopy_condition
                        ? CANOPY_CONDITION_LABELS[selected.item.latest_canopy_condition] ||
                          selected.item.latest_canopy_condition
                        : 'ثبت‌نشده'}
                    </div>
                  </div>
                ) : null}
              </aside>
            )}
          </div>

          {/* Progressive Disclosure: Advanced Map Settings */}
          <DetailsDisclosure title="جزئیات بیشتر و تنظیمات پیشرفته نقشه">
            <div className="space-y-4 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">فیلتر وضعیت بررسی پهنه‌های مشکوک</label>
                  <select
                    value={statusFilter}
                    onChange={(e) => setStatusFilter(e.target.value)}
                    className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white"
                  >
                    <option value="">همه وضعیت‌ها</option>
                    {Object.entries(WORKFLOW_STATUS_LABELS).map(([k, lbl]) => (
                      <option key={k} value={k}>
                        {lbl}
                      </option>
                    ))}
                  </select>
                </div>

                <div>
                  <label className="block font-semibold text-stone-700 mb-1">
                    میزان شفافیت لایه ماهواره‌ای ({Math.round(rasterOpacity * 100).toLocaleString('fa-IR')}٪)
                  </label>
                  <input
                    type="range"
                    min="0.2"
                    max="1"
                    step="0.05"
                    value={rasterOpacity}
                    onChange={(e) => setRasterOpacity(Number(e.target.value))}
                    className="w-full accent-forest-700 mt-1.5"
                  />
                </div>

                <div className="space-y-2 pt-1">
                  <span className="block font-semibold text-stone-700">لایه‌های روی نقشه و ابزارها</span>
                  <div className="flex flex-wrap items-center gap-4">
                    <label className="inline-flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={showAreas}
                        onChange={(e) => setShowAreas(e.target.checked)}
                        className="accent-forest-700"
                      />
                      <span>مرز محدوده</span>
                    </label>
                    <label className="inline-flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={showAnomalies}
                        onChange={(e) => setShowAnomalies(e.target.checked)}
                        className="accent-forest-700"
                      />
                      <span>پهنه‌های مشکوک</span>
                    </label>
                    <label className="inline-flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={pixelInspectEnabled}
                        onChange={(e) => setPixelInspectEnabled(e.target.checked)}
                        className="accent-forest-700"
                      />
                      <span>نمایش عدد شاخص با کلیک روی نقطه</span>
                    </label>
                    {mapData.sample_plots.length > 0 && (
                      <label className="inline-flex items-center gap-1.5 cursor-pointer">
                        <input
                          type="checkbox"
                          checked={showPlots}
                          onChange={(e) => setShowPlots(e.target.checked)}
                          className="accent-forest-700"
                        />
                        <span>قطعات نمونه</span>
                      </label>
                    )}
                  </div>
                </div>
              </div>
            </div>
          </DetailsDisclosure>
        </>
      )}
    </div>
  );
};
