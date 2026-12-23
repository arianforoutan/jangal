import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { CircleMarker, GeoJSON, MapContainer } from 'react-leaflet';
import {
  AlertTriangle,
  ArrowLeftRight,
  ArrowRight,
  CheckCircle2,
  ClipboardPlus,
  Download,
  Focus,
  History,
  Image as ImageIcon,
  Layers,
  Maximize2,
  X,
  ZoomIn,
} from 'lucide-react';
import { apiDownloadBlob, apiRequest, getStoredToken } from '../../services/apiClient';
import type { AnomalyDetail } from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  DecisionSupportNote,
  DetailsDisclosure,
  ErrorState,
  LoadingState,
  PageHeader,
  PriorityBadge,
  QualityBadge,
  SuccessBanner,
  WorkflowStatusBadge,
} from '../../components/ui/StateViews';
import {
  BaseTileLayer,
  DEFAULT_ZAGROS_CENTER,
  extractGeometryBounds,
  FitToGeometries,
  RasterOverlayTileLayer,
} from '../../components/map/LeafletHelpers';
import {
  CANOPY_CONDITION_LABELS,
  formatChangePercentOrDelta,
  formatJalaliDate,
  formatJalaliDateTime,
  formatPriorityLevel,
  METRIC_CHANGE_TYPE_LABELS,
  REVIEW_ACTION_LABELS,
  SEVERITY_LABELS,
  VISIT_RESULT_LABELS,
  WORKFLOW_STATUS_LABELS,
} from '../../utils/labels';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

const COMPONENT_LABELS: Record<string, string> = {
  intensity: 'شدت کاهش شاخص نسبت به مبنای مقایسه',
  persistence: 'تداوم تغییر در تصاویر دوره بررسی',
  extent: 'وسعت پهنه جنگلی',
  multi_index_agreement: 'هم‌زمانی کاهش در چند شاخص پوشش گیاهی',
  proximity_to_sample_plots: 'نزدیکی به قطعات نمونه زمینی',
  data_quality_factor: 'کیفیت تصاویر ماهواره‌ای بدون ابر',
};

interface LightboxImageInfo {
  title: string;
  dateLabel: string;
  sceneCode: string;
  layerLabel: string;
  url: string;
}

export const AnomalyDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { canReviewAnomalies } = useAuth();
  const queryClient = useQueryClient();

  const [selectedAction, setSelectedAction] = useState('refer_field_visit');
  const [comment, setComment] = useState('');
  const [internalNotes, setInternalNotes] = useState('');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  // GIS Locator Map controls (default 'area' so both Study Area boundary and Suspected Patch boundary are visible immediately)
  const [mapViewScope, setMapViewScope] = useState<'anomaly' | 'area'>('area');
  const [showMapRaster, setShowMapRaster] = useState<boolean>(true);

  // Before/After visual slider & lightbox zoom state
  const [visualLayerKind, setVisualLayerKind] = useState<'RGB' | 'NDVI'>('RGB');
  const [sliderPercent, setSliderPercent] = useState<number>(50);
  const [lightbox, setLightbox] = useState<LightboxImageInfo | null>(null);

  useEffect(() => {
    if (!lightbox) return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === 'Escape') setLightbox(null);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [lightbox]);

  const detailQuery = useQuery({
    queryKey: ['anomaly-detail', id],
    queryFn: () => apiRequest<AnomalyDetail>(`/anomalies/${id}`),
    enabled: Boolean(id),
  });

  const anom = detailQuery.data;

  const availableActions: { value: string; label: string }[] = [];
  if (anom) {
    if (anom.status === 'new') {
      availableActions.push({ value: 'start_review', label: 'شروع بررسی کارشناسی' });
    }
    if (['new', 'under_review', 'field_visit_completed'].includes(anom.status)) {
      availableActions.push(
        { value: 'refer_field_visit', label: 'ارجاع برای بازدید میدانی' },
        { value: 'approve', label: 'تأیید تغییر و ثبت برای پیگیری' },
        { value: 'reject', label: 'رد هشدار (تغییر عادی فصلی یا خطای ابر)' },
        { value: 'request_more_info', label: 'نیاز به بررسی و داده تکمیلی' },
      );
    }
    if (['approved', 'rejected', 'field_visit_completed'].includes(anom.status)) {
      availableActions.push({ value: 'close', label: 'بستن پرونده بررسی' });
    }
    if (['rejected', 'closed', 'approved'].includes(anom.status)) {
      availableActions.push({ value: 'reopen', label: 'بازگشایی پرونده' });
    }
    availableActions.push({ value: 'add_note', label: 'ثبت یادداشت کارشناسی بدون تغییر وضعیت' });
  }

  useEffect(() => {
    if (availableActions.length > 0 && !availableActions.some((a) => a.value === selectedAction)) {
      setSelectedAction(availableActions[0].value);
    }
  }, [anom?.status]);

  const reviewMutation = useMutation({
    mutationFn: async () => {
      if (comment.trim().length < 2) {
        throw new Error('لطفاً نظر و توضیح کارشناسی خود را وارد کنید.');
      }
      return apiRequest<AnomalyDetail>(`/anomalies/${id}/reviews`, {
        method: 'POST',
        body: JSON.stringify({
          action: selectedAction,
          comment: comment.trim(),
          internal_notes: internalNotes.trim() || undefined,
        }),
      });
    },
    onSuccess: (updated) => {
      setFeedback(`نظر کارشناسی ثبت شد. وضعیت فعلی: ${WORKFLOW_STATUS_LABELS[updated.status] || updated.status}`);
      setComment('');
      setActionError(null);
      void queryClient.invalidateQueries({ queryKey: ['anomaly-detail', id] });
      void queryClient.invalidateQueries({ queryKey: ['anomalies-paginated'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] });
    },
    onError: (err) => {
      setActionError(err instanceof Error ? err.message : 'خطا در ثبت نظر کارشناسی');
    },
  });

  const downloadAttachment = async (fileId: number) => {
    const { blob, filename } = await apiDownloadBlob(`/files/${fileId}/download`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  const centroidCoords = useMemo(() => {
    if (!anom?.geom) return null;
    const b = extractGeometryBounds(anom.geom);
    if (!b) return null;
    const c = b.getCenter();
    return { lat: c.lat, lon: c.lng };
  }, [anom?.geom]);

  if (detailQuery.isLoading) return <LoadingState message="در حال بارگذاری اطلاعات پهنه مشکوک..." />;
  if (detailQuery.isError || !anom) {
    return (
      <ErrorState
        message={detailQuery.error instanceof Error ? detailQuery.error.message : 'پهنه مورد نظر یافت نشد'}
        onRetry={() => void detailQuery.refetch()}
      />
    );
  }

  const ts = anom.evidence_json?.time_series || [];
  const components = anom.priority_breakdown_json?.components || {};
  const visEv = anom.evidence_json?.visual_evidence;
  const token = getStoredToken() || '';

  const beforeProductId =
    visualLayerKind === 'NDVI'
      ? visEv?.baseline_ndvi_product_id ?? visEv?.baseline_rgb_product_id
      : visEv?.baseline_rgb_product_id ?? visEv?.baseline_ndvi_product_id;
  const afterProductId =
    visualLayerKind === 'NDVI'
      ? visEv?.comparison_ndvi_product_id ?? visEv?.comparison_rgb_product_id
      : visEv?.comparison_rgb_product_id ?? visEv?.comparison_ndvi_product_id;

  const activeLayerTitle =
    visualLayerKind === 'NDVI' ? 'شاخص سبزینگی پوشش گیاهی (NDVI)' : 'تصویر واقعی ماهواره‌ای (RGB)';

  const beforeSceneCode =
    visEv?.baseline_product_code || anom.evidence_json?.source_datasets?.[0] || 'Sentinel-2 L2A';
  const afterSceneCode =
    visEv?.comparison_product_code ||
    anom.evidence_json?.source_datasets?.[anom.evidence_json.source_datasets.length - 1] ||
    'Sentinel-2 L2A';

  const beforePreviewUrl = beforeProductId
    ? `${API_BASE}/rasters/${beforeProductId}/preview.png?max_dim=560&token=${encodeURIComponent(token)}`
    : null;
  const afterPreviewUrl = afterProductId
    ? `${API_BASE}/rasters/${afterProductId}/preview.png?max_dim=560&token=${encodeURIComponent(token)}`
    : null;
  const changePreviewUrl = visEv?.temporal_change_product_id
    ? `${API_BASE}/rasters/${visEv.temporal_change_product_id}/preview.png?max_dim=560&token=${encodeURIComponent(token)}`
    : null;

  const mapRasterProductId = visEv?.comparison_rgb_product_id || visEv?.comparison_ndvi_product_id || null;
  const mapRasterTileUrl = mapRasterProductId
    ? `${API_BASE}/rasters/${mapRasterProductId}/tiles/{z}/{x}/{y}.png?token=${encodeURIComponent(token)}`
    : null;

  const persistencePct =
    anom.evidence_json?.persistence_ratio != null
      ? Math.round(anom.evidence_json.persistence_ratio * 100)
      : null;
  const changeFormatted = formatChangePercentOrDelta(anom.change_value, anom.baseline_value);

  return (
    <div className="space-y-5">
      <PageHeader
        title={anom.location_title}
        subtitle={`محدوده جنگلی: ${anom.area_name} — مساحت پهنه مشکوک: ${anom.area_ha.toLocaleString('fa-IR')} هکتار`}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canReviewAnomalies && (
              <Link
                to={`/visits?anomalyId=${anom.id}`}
                className="inline-flex items-center gap-1.5 px-4 py-2 text-xs bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg"
              >
                <ClipboardPlus className="w-4 h-4" />
                <span>ثبت نتیجه بازدید میدانی</span>
              </Link>
            )}
            <Link
              to={`/map?areaId=${anom.area_id}&anomalyId=${anom.id}`}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white rounded-lg hover:bg-stone-50 text-stone-800 font-semibold"
            >
              <Maximize2 className="w-3.5 h-3.5 text-forest-700" />
              <span>نمایش در نقشه پایش</span>
            </Link>
            <Link
              to="/anomalies"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white rounded-lg hover:bg-stone-50 text-stone-700 font-medium"
            >
              <ArrowRight className="w-4 h-4" />
              <span>بازگشت به فهرست</span>
            </Link>
          </div>
        }
      />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}

      {/* 4 Clear Summary Cards: Change Type, Magnitude, Visit Priority, Expert Review Status */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-sm">
        <div className="bg-white border border-stone-200 rounded-xl p-4 shadow-sm">
          <span className="text-xs text-stone-500 block">نوع تغییر مشاهده‌شده</span>
          <strong className="text-stone-900 mt-1.5 block">
            {METRIC_CHANGE_TYPE_LABELS[anom.metric] || anom.metric}
          </strong>
          <span className="text-xs text-stone-500 mt-1 block">تاریخ شناسایی: {formatJalaliDate(anom.created_at)}</span>
        </div>

        <div className="bg-white border border-stone-200 rounded-xl p-4 shadow-sm">
          <span className="text-xs text-stone-500 block">میزان تغییر نسبت به مبنای مقایسه</span>
          <strong className="text-lg font-bold text-rose-800 ltr-num mt-1 block">{changeFormatted}</strong>
          <span className="text-xs text-stone-500 mt-0.5 block ltr-num font-mono">
            {anom.baseline_value.toFixed(2)} → {anom.comparison_value.toFixed(2)} ({anom.metric})
          </span>
        </div>

        <div className="bg-white border border-stone-200 rounded-xl p-4 shadow-sm">
          <span className="text-xs text-stone-500 block">سطح اولویت بازدید میدانی</span>
          <div className="mt-2 flex items-center gap-2">
            <PriorityBadge score={anom.priority_score} />
          </div>
          <span className="text-xs text-stone-500 mt-1.5 block">
            {anom.priority_score >= 0.7
              ? 'پیشنهاد بازدید در اولویت نخست'
              : anom.priority_score >= 0.45
              ? 'نیازمند بررسی کارشناسی و پایش'
              : 'اولویت پایین — پایش دوره‌ای'}
          </span>
        </div>

        <div className="bg-white border border-stone-200 rounded-xl p-4 shadow-sm">
          <span className="text-xs text-stone-500 block">وضعیت بررسی کارشناس</span>
          <div className="mt-2">
            <WorkflowStatusBadge status={anom.status} />
          </div>
          <span className="text-xs text-stone-500 mt-1.5 block">
            بازدیدهای ثبت‌شده: {anom.field_visits.length.toLocaleString('fa-IR')} مورد
          </span>
        </div>
      </div>

      {/* Real GIS Locator Map + Concise Evidence Summary & Before/After Image Comparison Slider */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch">
        {/* GIS Locator Map with Both Study Area Boundary & Suspected Patch Polygon */}
        <div className="lg:col-span-5 bg-white border border-stone-200 rounded-xl overflow-hidden flex flex-col shadow-sm">
          <div className="px-4 py-3 border-b border-stone-200 flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-sm font-bold text-stone-900">نقشه GIS موقعیت پهنه</span>
            <div className="flex items-center gap-1.5">
              <div className="inline-flex rounded-lg border border-stone-300 overflow-hidden bg-stone-50">
                <button
                  type="button"
                  onClick={() => setMapViewScope('anomaly')}
                  className={`px-2.5 py-1 font-medium inline-flex items-center gap-1 ${
                    mapViewScope === 'anomaly' ? 'bg-forest-800 text-white' : 'text-stone-700 hover:bg-stone-100'
                  }`}
                >
                  <Focus className="w-3 h-3" />
                  <span>نمای پهنه</span>
                </button>
                {anom.area_geom && (
                  <button
                    type="button"
                    onClick={() => setMapViewScope('area')}
                    className={`px-2.5 py-1 font-medium ${
                      mapViewScope === 'area' ? 'bg-forest-800 text-white' : 'text-stone-700 hover:bg-stone-100'
                    }`}
                  >
                    کل محدوده
                  </button>
                )}
              </div>

              {mapRasterTileUrl && (
                <button
                  type="button"
                  onClick={() => setShowMapRaster((v) => !v)}
                  className={`px-2.5 py-1 rounded-lg border font-medium inline-flex items-center gap-1 ${
                    showMapRaster
                      ? 'bg-forest-50 border-forest-600 text-forest-900'
                      : 'bg-white border-stone-300 text-stone-700 hover:bg-stone-50'
                  }`}
                  title="نمایش لایه تصویر واقعی ماهواره‌ای روی نقشه موقعیت"
                >
                  <Layers className="w-3 h-3" />
                  <span>تصویر ماهواره</span>
                </button>
              )}
            </div>
          </div>

          <div className="flex-1 min-h-[340px] w-full relative">
            <MapContainer center={DEFAULT_ZAGROS_CENTER} zoom={15} className="h-full w-full">
              <BaseTileLayer showScale />
              <FitToGeometries
                geometries={anom.area_geom ? [anom.area_geom, anom.geom] : [anom.geom]}
                focusGeometry={mapViewScope === 'anomaly' ? anom.geom : anom.area_geom || anom.geom}
                fitKey={`anom-${anom.id}-scope-${mapViewScope}`}
                maxZoom={15}
                focusMaxZoom={mapViewScope === 'anomaly' ? 16 : 15}
              />

              {showMapRaster && mapRasterTileUrl && (
                <RasterOverlayTileLayer
                  url={mapRasterTileUrl}
                  wgs84Bounds={visEv?.raster_wgs84_bounds}
                  opacity={0.92}
                  zIndex={290}
                />
              )}

              {anom.area_geom && (
                <GeoJSON
                  key={`parent-area-${anom.area_id}`}
                  data={anom.area_geom as never}
                  style={{
                    color: '#166534',
                    weight: 2.3,
                    dashArray: '6 4',
                    fillColor: '#22c55e',
                    fillOpacity: showMapRaster ? 0.0 : 0.07,
                  }}
                />
              )}

              <GeoJSON
                key={`anom-poly-${anom.id}`}
                data={anom.geom as never}
                style={{
                  color: '#be123c',
                  weight: 3.4,
                  fillColor: '#e11d48',
                  fillOpacity: 0.45,
                }}
              />

              {mapViewScope === 'area' && centroidCoords && (
                <CircleMarker
                  center={[centroidCoords.lat, centroidCoords.lon]}
                  radius={12}
                  pathOptions={{
                    color: '#be123c',
                    weight: 2,
                    dashArray: '3 3',
                    fillColor: '#e11d48',
                    fillOpacity: 0.12,
                  }}
                />
              )}
            </MapContainer>
          </div>

          {/* GIS Legend & Coordinates Footer */}
          <div className="px-4 py-2.5 bg-stone-50 border-t border-stone-200 flex flex-wrap items-center justify-between gap-2 text-[11px] text-stone-700">
            <div className="flex flex-wrap items-center gap-3">
              {anom.area_geom && (
                <span className="inline-flex items-center gap-1.5">
                  <span className="w-3.5 h-2.5 rounded-sm border-2 border-dashed border-forest-700 inline-block" />
                  <span>
                    مرز محدوده ({(anom.area_total_ha || 0).toLocaleString('fa-IR')} هکتار)
                  </span>
                </span>
              )}
              <span className="inline-flex items-center gap-1.5">
                <span className="w-3.5 h-2.5 rounded-sm border-2 border-rose-700 bg-rose-500/40 inline-block" />
                <span>مرز پهنه مشکوک ({anom.area_ha.toLocaleString('fa-IR')} هکتار)</span>
              </span>
            </div>
            {centroidCoords && (
              <span className="ltr-num font-mono text-stone-500">
                {centroidCoords.lat.toFixed(5)}°N, {centroidCoords.lon.toFixed(5)}°E
              </span>
            )}
          </div>
        </div>

        {/* Concise Satellite Summary + Interactive Before/After Slider */}
        <div className="lg:col-span-7 bg-white border border-stone-200 rounded-xl p-5 space-y-4 text-sm shadow-sm">
          {/* Concise, Readable Summary (replacing the long technical paragraph) */}
          <div className="space-y-2">
            <h2 className="text-base font-bold text-stone-900">خلاصه شواهد ماهواره‌ای</h2>
            <div className="bg-stone-50 border border-stone-200 rounded-lg p-3.5 space-y-1.5 text-xs sm:text-sm text-stone-800 leading-relaxed">
              <p>
                در این لکه به مساحت <strong>{anom.area_ha.toLocaleString('fa-IR')} هکتار</strong>، شاخص{' '}
                <strong>{METRIC_CHANGE_TYPE_LABELS[anom.metric] || anom.metric}</strong> نسبت به مبنای مقایسه به میزان{' '}
                <strong className="text-rose-800 ltr-num">{changeFormatted}</strong> کاهش یافته است (از{' '}
                <span className="ltr-num font-mono font-semibold">{anom.baseline_value.toFixed(2)}</span> به{' '}
                <span className="ltr-num font-mono font-semibold">{anom.comparison_value.toFixed(2)}</span>).
              </p>
              <p className="text-xs text-stone-600">
                {anom.evidence_json?.first_observed_at && anom.evidence_json?.last_observed_at ? (
                  <>
                    بازه مشاهده تغییر: <strong>{formatJalaliDate(anom.evidence_json.first_observed_at)}</strong> تا{' '}
                    <strong>{formatJalaliDate(anom.evidence_json.last_observed_at)}</strong>
                    {persistencePct != null ? ` (تداوم در ${persistencePct.toLocaleString('fa-IR')}٪ تصاویر دوره)` : ''}
                    {' — '}
                  </>
                ) : null}
                سطح اولویت بازدید: <strong>{formatPriorityLevel(anom.priority_score)}</strong> (تشخیص نهایی علت تغییر نیازمند بررسی کارشناس است).
              </p>
            </div>
          </div>

          {/* Interactive Before / After Satellite Image Comparison */}
          {visEv && (beforePreviewUrl || afterPreviewUrl || changePreviewUrl) && (
            <div className="space-y-3 pt-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-bold text-stone-900 flex items-center gap-1.5">
                  <ImageIcon className="w-4 h-4 text-forest-700" />
                  <span>مقایسه تصاویر قبل و بعد ماهواره Sentinel-2</span>
                </h3>

                <div className="inline-flex rounded-lg border border-stone-300 overflow-hidden bg-stone-50 text-xs">
                  <button
                    type="button"
                    onClick={() => setVisualLayerKind('RGB')}
                    className={`px-3 py-1 font-semibold transition-colors ${
                      visualLayerKind === 'RGB' ? 'bg-forest-800 text-white' : 'text-stone-700 hover:bg-stone-100'
                    }`}
                  >
                    تصویر واقعی (RGB)
                  </button>
                  {(visEv.baseline_ndvi_product_id || visEv.comparison_ndvi_product_id) && (
                    <button
                      type="button"
                      onClick={() => setVisualLayerKind('NDVI')}
                      className={`px-3 py-1 font-semibold transition-colors ${
                        visualLayerKind === 'NDVI' ? 'bg-forest-800 text-white' : 'text-stone-700 hover:bg-stone-100'
                      }`}
                    >
                      شاخص سبزینگی (NDVI)
                    </button>
                  )}
                </div>
              </div>

              {beforePreviewUrl && afterPreviewUrl ? (
                <div className="grid grid-cols-1 md:grid-cols-12 gap-3 items-stretch">
                  {/* Before/After Interactive Slider */}
                  <div className="md:col-span-8 border border-stone-200 rounded-xl p-3 bg-stone-50/70 flex flex-col justify-between space-y-2.5">
                    <div
                      dir="ltr"
                      className="relative h-56 w-full rounded-lg border border-stone-300 bg-stone-100 overflow-hidden select-none"
                    >
                      {/* Base Layer: AFTER (Comparison Period) */}
                      <img
                        src={afterPreviewUrl}
                        alt="تصویر دوره جدید"
                        className="absolute inset-0 w-full h-full object-contain pointer-events-none"
                      />

                      {/* Clipped Top Layer: BEFORE (Baseline Period) */}
                      <div
                        className="absolute inset-0 pointer-events-none"
                        style={{ clipPath: `inset(0 ${100 - sliderPercent}% 0 0)` }}
                      >
                        <img
                          src={beforePreviewUrl}
                          alt="تصویر مبنای مقایسه"
                          className="w-full h-full object-contain"
                        />
                      </div>

                      {/* Vertical Slider Handle Line */}
                      <div
                        className="pointer-events-none absolute top-0 bottom-0 w-0.5 bg-white shadow-[0_0_6px_rgba(0,0,0,0.75)]"
                        style={{ left: `${sliderPercent}%` }}
                      >
                        <div className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 w-7 h-7 rounded-full bg-forest-800 text-white border-2 border-white shadow flex items-center justify-center">
                          <ArrowLeftRight className="w-3.5 h-3.5" />
                        </div>
                      </div>

                      {/* Invisible Full-Area Range Input for Smooth Dragging */}
                      <input
                        type="range"
                        min={2}
                        max={98}
                        value={sliderPercent}
                        aria-label="اسلایدر مقایسه تصویر قبل و بعد"
                        onChange={(e) => setSliderPercent(Number(e.target.value))}
                        className="absolute inset-0 w-full h-full opacity-0 cursor-ew-resize z-10"
                      />

                      {/* Before & After Corner Pills */}
                      <span
                        dir="rtl"
                        className="pointer-events-none absolute top-2 left-2 px-2.5 py-1 rounded-md bg-stone-900/80 text-white text-[11px] font-semibold"
                      >
                        قبل (مبنا): {formatJalaliDate(visEv.baseline_date)}
                      </span>
                      <span
                        dir="rtl"
                        className="pointer-events-none absolute top-2 right-2 px-2.5 py-1 rounded-md bg-forest-900/85 text-white text-[11px] font-semibold"
                      >
                        بعد (جدید): {formatJalaliDate(visEv.comparison_date)}
                      </span>
                    </div>

                    {/* Metadata & Zoom Buttons for Before and After */}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-[11px]">
                      <div className="p-2 rounded-lg bg-white border border-stone-200 flex items-start justify-between gap-2 overflow-hidden">
                        <div className="min-w-0 flex-1 overflow-hidden">
                          <div className="font-bold text-stone-800">
                            تصویر قبل: {formatJalaliDate(visEv.baseline_date)}
                          </div>
                          <div className="text-stone-500 truncate">لایه: {activeLayerTitle}</div>
                          <div
                            dir="ltr"
                            className="text-stone-500 font-mono text-[10px] truncate text-left mt-0.5"
                            title={beforeSceneCode}
                          >
                            {beforeSceneCode}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            setLightbox({
                              title: 'تصویر مبنای مقایسه (قبل از تغییر)',
                              dateLabel: `${formatJalaliDate(visEv.baseline_date)} (${visEv.baseline_date || ''})`,
                              sceneCode: beforeSceneCode,
                              layerLabel: activeLayerTitle,
                              url: `${API_BASE}/rasters/${beforeProductId}/preview.png?max_dim=920&token=${encodeURIComponent(token)}`,
                            })
                          }
                          className="p-1.5 rounded-md border border-stone-300 bg-stone-50 hover:bg-stone-100 text-stone-700 shrink-0"
                          title="بزرگ‌نمایی تصویر قبل"
                        >
                          <ZoomIn className="w-3.5 h-3.5" />
                        </button>
                      </div>

                      <div className="p-2 rounded-lg bg-white border border-stone-200 flex items-start justify-between gap-2 overflow-hidden">
                        <div className="min-w-0 flex-1 overflow-hidden">
                          <div className="font-bold text-stone-800">
                            تصویر بعد: {formatJalaliDate(visEv.comparison_date)}
                          </div>
                          <div className="text-stone-500 truncate">لایه: {activeLayerTitle}</div>
                          <div
                            dir="ltr"
                            className="text-stone-500 font-mono text-[10px] truncate text-left mt-0.5"
                            title={afterSceneCode}
                          >
                            {afterSceneCode}
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() =>
                            setLightbox({
                              title: 'تصویر دوره بررسی جدید (بعد از تغییر)',
                              dateLabel: `${formatJalaliDate(visEv.comparison_date)} (${visEv.comparison_date || ''})`,
                              sceneCode: afterSceneCode,
                              layerLabel: activeLayerTitle,
                              url: `${API_BASE}/rasters/${afterProductId}/preview.png?max_dim=920&token=${encodeURIComponent(token)}`,
                            })
                          }
                          className="p-1.5 rounded-md border border-stone-300 bg-stone-50 hover:bg-stone-100 text-stone-700 shrink-0"
                          title="بزرگ‌نمایی تصویر بعد"
                        >
                          <ZoomIn className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  </div>

                  {/* Temporal Change Difference Map Card */}
                  {changePreviewUrl && (
                    <div className="md:col-span-4 border border-stone-200 rounded-xl p-3 bg-stone-50/70 flex flex-col justify-between space-y-2 text-[11px]">
                      <div className="flex items-center justify-between">
                        <span className="font-bold text-rose-900">نقشه تفاضل تغییرات</span>
                        <button
                          type="button"
                          onClick={() =>
                            setLightbox({
                              title: 'نقشه تغییرات شاخص پوشش گیاهی (تفاضل دو دوره)',
                              dateLabel: `${formatJalaliDate(visEv.baseline_date)} ← ${formatJalaliDate(visEv.comparison_date)}`,
                              sceneCode: `${beforeSceneCode.slice(0, 26)} → ${afterSceneCode.slice(0, 26)}`,
                              layerLabel: `تفاضل شاخص ${anom.metric}`,
                              url: `${API_BASE}/rasters/${visEv.temporal_change_product_id}/preview.png?max_dim=920&token=${encodeURIComponent(token)}`,
                            })
                          }
                          className="inline-flex items-center gap-1 px-2 py-1 rounded-md border border-stone-300 bg-white hover:bg-stone-100 text-stone-700 font-semibold"
                        >
                          <ZoomIn className="w-3 h-3" />
                          <span>بزرگ‌نمایی</span>
                        </button>
                      </div>

                      <div className="h-44 rounded-lg border border-stone-300 bg-stone-100 flex items-center justify-center overflow-hidden p-1">
                        <img
                          src={changePreviewUrl}
                          alt="نقشه تغییرات شاخص"
                          className="max-h-full max-w-full object-contain cursor-zoom-in"
                          onClick={() =>
                            setLightbox({
                              title: 'نقشه تغییرات شاخص پوشش گیاهی (تفاضل دو دوره)',
                              dateLabel: `${formatJalaliDate(visEv.baseline_date)} ← ${formatJalaliDate(visEv.comparison_date)}`,
                              sceneCode: `${beforeSceneCode.slice(0, 26)} → ${afterSceneCode.slice(0, 26)}`,
                              layerLabel: `تفاضل شاخص ${anom.metric}`,
                              url: `${API_BASE}/rasters/${visEv.temporal_change_product_id}/preview.png?max_dim=920&token=${encodeURIComponent(token)}`,
                            })
                          }
                        />
                      </div>

                      <div className="p-2 rounded-lg bg-white border border-stone-200 space-y-0.5 text-stone-600">
                        <div>
                          شاخص تفاضل: <strong className="text-stone-900 ltr-num font-mono">{anom.metric}</strong>
                        </div>
                        <div>نقاط قرمز نشان‌دهنده کاهش پوشش گیاهی نسبت به دوره مبنا هستند.</div>
                      </div>
                    </div>
                  )}
                </div>
              ) : null}
            </div>
          )}
        </div>
      </div>

      {/* Expert Review Action Form + Field Visit & Review History */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="bg-white border border-stone-200 rounded-xl p-5 text-sm space-y-4 shadow-sm">
          <h2 className="text-base font-bold text-stone-900 pb-2.5 border-b border-stone-200">
            ثبت نظر کارشناس و تعیین وضعیت
          </h2>

          {anom.internal_notes && (
            <div className="p-3 bg-stone-50 border border-stone-200 rounded-lg text-xs text-stone-700">
              <strong className="text-stone-900">یادداشت هماهنگی: </strong>
              {anom.internal_notes}
            </div>
          )}

          {!canReviewAnomalies ? (
            <div className="p-3.5 bg-stone-50 border border-stone-200 rounded-lg text-xs text-stone-600">
              ثبت تصمیم کارشناسی ویژه کارشناسان پایش جنگل و مدیر سامانه است.
            </div>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                reviewMutation.mutate();
              }}
              className="space-y-3.5 text-xs"
            >
              {actionError && (
                <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg flex items-center gap-2">
                  <AlertTriangle className="w-4 h-4 shrink-0" />
                  <span>{actionError}</span>
                </div>
              )}

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">تصمیم کارشناسی *</label>
                <select
                  value={selectedAction}
                  onChange={(e) => setSelectedAction(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white"
                >
                  {availableActions.map((act) => (
                    <option key={act.value} value={act.value}>
                      {act.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">توضیح و نظر کارشناس *</label>
                <textarea
                  required
                  rows={3}
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg"
                  placeholder="مشاهدات و علت تصمیم خود را بنویسید..."
                />
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">یادداشت هماهنگی بازدید (اختیاری)</label>
                <input
                  value={internalNotes}
                  onChange={(e) => setInternalNotes(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg"
                  placeholder="مثلاً: مسیر دسترسی یا هماهنگی با واحد جنگلبانی..."
                />
              </div>

              <button
                type="submit"
                disabled={reviewMutation.isPending}
                className="w-full py-2.5 px-4 bg-forest-800 hover:bg-forest-900 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
              >
                {reviewMutation.isPending ? 'در حال ثبت...' : 'ثبت نظر کارشناس'}
              </button>
            </form>
          )}
        </div>

        <div className="space-y-4">
          <div className="bg-white border border-stone-200 rounded-xl p-5 text-xs shadow-sm">
            <h2 className="text-base font-bold text-stone-900 pb-2.5 border-b border-stone-200 flex items-center gap-2">
              <CheckCircle2 className="w-4 h-4 text-forest-700" />
              <span>نتایج بازدید میدانی ({anom.field_visits.length.toLocaleString('fa-IR')})</span>
            </h2>
            {anom.field_visits.length === 0 ? (
              <p className="text-stone-500 py-5 text-sm">هنوز داده‌ای ثبت نشده است</p>
            ) : (
              <div className="divide-y divide-stone-100 mt-2">
                {anom.field_visits.map((v) => (
                  <div key={v.id} className="py-3 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-stone-900">کارشناس بازدیدکننده: {v.observer_name}</span>
                      <span className="text-stone-500">تاریخ بازدید: {formatJalaliDate(v.visit_date)}</span>
                    </div>
                    <div className="text-forest-900 font-semibold">
                      نتیجه بازدید: {VISIT_RESULT_LABELS[v.result] || v.result}
                    </div>
                    <div className="text-stone-600">
                      وضعیت تاج درختان: {CANOPY_CONDITION_LABELS[v.canopy_condition] || v.canopy_condition} | شدت:{' '}
                      {v.severity ? SEVERITY_LABELS[v.severity] || v.severity : '—'}
                    </div>
                    {v.notes && <p className="text-stone-700 bg-stone-50 p-2.5 rounded-lg">{v.notes}</p>}
                    {v.attachments.length > 0 && (
                      <div className="flex flex-wrap gap-2 pt-1">
                        {v.attachments.map((att) => (
                          <button
                            key={att.id}
                            type="button"
                            onClick={() => void downloadAttachment(att.file_id)}
                            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-stone-100 hover:bg-stone-200 text-stone-800 border border-stone-300"
                          >
                            <Download className="w-3 h-3" />
                            <span>{att.caption || att.data_file?.original_name || 'دریافت پیوست'}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-white border border-stone-200 rounded-xl p-5 text-xs shadow-sm">
            <h2 className="text-base font-bold text-stone-900 pb-2.5 border-b border-stone-200 flex items-center gap-2">
              <History className="w-4 h-4 text-forest-700" />
              <span>سوابق بررسی کارشناسی ({anom.review_events.length.toLocaleString('fa-IR')})</span>
            </h2>
            {anom.review_events.length === 0 ? (
              <p className="text-stone-500 py-5 text-sm">هنوز اقدامی روی این پهنه ثبت نشده است.</p>
            ) : (
              <div className="divide-y divide-stone-100 mt-2 max-h-60 overflow-y-auto">
                {anom.review_events.map((ev) => (
                  <div key={ev.id} className="py-2.5 space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-stone-800">{REVIEW_ACTION_LABELS[ev.action] || ev.action}</span>
                      <span className="text-stone-500">{formatJalaliDateTime(ev.created_at)}</span>
                    </div>
                    <div className="text-stone-500">
                      توسط: {ev.actor_name} | وضعیت:{' '}
                      <strong>{WORKFLOW_STATUS_LABELS[ev.from_status] || ev.from_status}</strong> ←{' '}
                      <strong>{WORKFLOW_STATUS_LABELS[ev.to_status] || ev.to_status}</strong>
                    </div>
                    <p className="text-stone-700">{ev.comment}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Collapsible Technical Details & Calculation Method */}
      <DetailsDisclosure title="جزئیات فنی و روش محاسبه">
        <div className="space-y-4 text-xs">
          <div className="p-3 bg-stone-50 border border-stone-200 rounded-lg text-stone-700 leading-relaxed">
            <strong className="text-stone-900 block mb-1">شرح کامل خروجی الگوریتم:</strong>
            {anom.explanation}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 bg-stone-50 p-3 rounded-lg border border-stone-200">
            <div>
              <span className="text-stone-500 block">شناسه پهنه</span>
              <strong className="ltr-num font-mono text-stone-900">{anom.code}</strong>
            </div>
            <div>
              <span className="text-stone-500 block">شاخص‌های مؤثر</span>
              <strong className="ltr-num font-mono text-stone-900">
                {(anom.evidence_json?.supporting_indices || [anom.metric]).join(', ')}
              </strong>
            </div>
            <div>
              <span className="text-stone-500 block">کیفیت داده ماهواره‌ای</span>
              <div className="mt-0.5">
                <QualityBadge level={anom.data_quality} />
              </div>
            </div>
            <div>
              <span className="text-stone-500 block">امتیاز عددی اولویت و نسخه روش</span>
              <strong className="ltr-num font-mono text-stone-900">
                {anom.priority_score.toFixed(2)} ({anom.method_version})
              </strong>
            </div>
          </div>

          {ts.length >= 2 && (
            <div>
              <div className="font-bold text-stone-800 mb-2">
                سری زمانی مقادیر میانه شاخص ({anom.metric}) روی پیکسل‌های پهنه:
              </div>
              <div className="flex flex-wrap gap-2">
                {ts.map((pt, i) => (
                  <div key={i} className="px-3 py-1.5 rounded-lg bg-stone-50 border border-stone-200">
                    <span className="text-stone-500">{formatJalaliDate(pt.date)} </span>
                    <span className="ltr-num font-mono text-stone-400">({pt.date}): </span>
                    <strong className="ltr-num font-mono text-stone-900">{pt.value.toFixed(3)}</strong>
                  </div>
                ))}
              </div>
            </div>
          )}

          {anom.evidence_json?.source_datasets && anom.evidence_json.source_datasets.length > 0 && (
            <div>
              <div className="font-bold text-stone-800 mb-1.5">شناسه‌های رسمی تصاویر Sentinel-2 مورد استفاده در محاسبه:</div>
              <div className="flex flex-wrap gap-1.5">
                {anom.evidence_json.source_datasets.map((sid) => (
                  <span
                    key={sid}
                    className="px-2.5 py-1 rounded bg-stone-50 border border-stone-200 ltr-num font-mono text-[11px] text-stone-700"
                  >
                    {sid}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-stone-100">
            <div>
              <div className="font-bold text-stone-800 mb-2">عوامل و وزن‌های محاسبه اولویت بازدید</div>
              <div className="space-y-2">
                {Object.entries(components).map(([compKey, val]) => {
                  const pct = Math.round(Number(val) * 100);
                  return (
                    <div key={compKey}>
                      <div className="flex justify-between text-stone-600 mb-0.5">
                        <span>{COMPONENT_LABELS[compKey] || compKey}</span>
                        <span className="ltr-num font-mono">{pct}٪</span>
                      </div>
                      <div className="w-full h-1.5 bg-stone-100 rounded overflow-hidden">
                        <div className="h-full bg-forest-700" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {anom.limitations_json.length > 0 && (
              <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-3">
                <div className="font-bold text-amber-950 mb-1.5">ملاحظات کارشناسی تفسیر داده‌ها</div>
                <ul className="list-disc pr-4 space-y-1 text-amber-950 leading-relaxed">
                  {anom.limitations_json.map((lim) => (
                    <li key={lim}>{lim}</li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </div>
      </DetailsDisclosure>

      <DecisionSupportNote />

      {/* Full-Screen Zoom Lightbox Modal */}
      {lightbox && (
        <div
          className="fixed inset-0 z-[1000] bg-black/75 flex items-center justify-center p-4"
          onClick={() => setLightbox(null)}
        >
          <div
            className="bg-white rounded-2xl max-w-4xl w-full overflow-hidden shadow-2xl border border-stone-300"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-stone-200 flex items-center justify-between gap-3">
              <div>
                <h3 className="text-sm sm:text-base font-bold text-stone-900">{lightbox.title}</h3>
                <div className="text-xs text-stone-600 mt-0.5 flex flex-wrap items-center gap-x-4 gap-y-1">
                  <span>تاریخ: {lightbox.dateLabel}</span>
                  <span>لایه: {lightbox.layerLabel}</span>
                  <span className="ltr-num font-mono text-[11px] text-stone-500">{lightbox.sceneCode}</span>
                </div>
              </div>
              <button
                type="button"
                onClick={() => setLightbox(null)}
                aria-label="بستن بزرگ‌نمایی"
                className="p-2 rounded-lg text-stone-600 hover:bg-stone-100 hover:text-stone-900"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-4 bg-stone-100 flex items-center justify-center max-h-[75vh] overflow-auto">
              <img
                src={lightbox.url}
                alt={lightbox.title}
                className="max-h-[68vh] max-w-full object-contain rounded-lg"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
