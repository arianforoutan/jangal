import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { ArrowLeftRight, Calendar, Eye, Info, Map as MapIcon, Play } from 'lucide-react';
import { apiRequest, getStoredToken } from '../../services/apiClient';
import type {
  AnalysisRun,
  Area,
  AreaTimelineResponse,
  TimelineAggregatedPeriod,
  TimelineObservationPoint,
} from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  DetailsDisclosure,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  SuccessBanner,
} from '../../components/ui/StateViews';
import { formatJalaliDate, JOB_STATUS_LABELS } from '../../utils/labels';

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1';

const SEASON_OPTIONS = [
  { value: 'summer', label: 'تابستان (مقایسه هم‌فصل تابستان‌های هر سال — پیشنهادی)' },
  { value: 'spring', label: 'بهار (مقایسه هم‌فصل بهارهای هر سال)' },
  { value: 'autumn', label: 'پاییز (مقایسه هم‌فصل پاییزهای هر سال)' },
  { value: 'winter', label: 'زمستان (مقایسه هم‌فصل زمستان‌های هر سال)' },
  { value: 'all', label: 'همه فصل‌ها (روند فصلی کامل)' },
];

type ChartMetricTab = 'NDVI' | 'NDMI' | 'NDRE';

const METRIC_META: Record<
  ChartMetricTab,
  {
    title: string;
    shortName: string;
    description: string;
    key: 'ndvi_median' | 'ndmi_median' | 'ndre_median';
    deltaKey: 'delta_ndvi' | 'delta_ndmi' | 'delta_ndre';
    color: string;
    minDomain: number;
    maxDomain: number;
  }
> = {
  NDVI: {
    title: 'روند تغییرات شاخص سبزینگی پوشش گیاهی (NDVI)',
    shortName: 'NDVI',
    description: 'مقایسه وضعیت سبزینگی محدوده در شرایط فصلی مشابه نسبت به خط مبنا',
    key: 'ndvi_median',
    deltaKey: 'delta_ndvi',
    color: '#15803d',
    minDomain: 0.05,
    maxDomain: 0.45,
  },
  NDMI: {
    title: 'روند تغییرات شاخص رطوبت پوشش گیاهی (NDMI)',
    shortName: 'NDMI',
    description: 'بررسی تغییرات رطوبت تاج درختان برای پایش تنش خشکی نسبت به خط مبنا',
    key: 'ndmi_median',
    deltaKey: 'delta_ndmi',
    color: '#0284c7',
    minDomain: -0.22,
    maxDomain: 0.22,
  },
  NDRE: {
    title: 'روند تغییرات شاخص شادابی برگ (NDRE)',
    shortName: 'NDRE',
    description: 'شاخص تکمیلی حساس به کاهش شادابی و کلروفیل تاج‌پوشش جنگل',
    key: 'ndre_median',
    deltaKey: 'delta_ndre',
    color: '#7c3aed',
    minDomain: 0.02,
    maxDomain: 0.35,
  },
};

const PERIOD_STATUS_BADGE: Record<string, { label: string; cls: string }> = {
  valid: { label: 'داده معتبر', cls: 'bg-emerald-50 text-emerald-800 border-emerald-200' },
  low_quality: { label: 'پوشش معتبر محدود', cls: 'bg-amber-50 text-amber-900 border-amber-200' },
  insufficient_data: {
    label: 'داده ناکافی (ابر بالا / پردازش‌نشده)',
    cls: 'bg-orange-50 text-orange-900 border-orange-300',
  },
  missing: { label: 'داده مفقود (بدون تصویر)', cls: 'bg-stone-100 text-stone-600 border-stone-300' },
};

interface IndexedValidPoint {
  idx: number;
  period: TimelineAggregatedPeriod;
  value: number;
}

const ReadableTimeSeriesChart: React.FC<{
  title: string;
  shortName: string;
  description: string;
  areaName: string;
  periods: TimelineAggregatedPeriod[];
  metricKey: 'ndvi_median' | 'ndmi_median' | 'ndre_median';
  deltaKey: 'delta_ndvi' | 'delta_ndmi' | 'delta_ndre';
  baselineValue: number | null | undefined;
  baselineYears: number[];
  seasonFilter: string;
  strokeColor: string;
  minDomain: number;
  maxDomain: number;
  selectedPeriodKey: string;
  onSelectPeriod: (period: TimelineAggregatedPeriod) => void;
}> = ({
  title,
  shortName,
  description,
  areaName,
  periods,
  metricKey,
  deltaKey,
  baselineValue,
  baselineYears,
  seasonFilter,
  strokeColor,
  minDomain,
  maxDomain,
  selectedPeriodKey,
  onSelectPeriod,
}) => {
  // Build strictly contiguous segments so lines NEVER bridge across missing or insufficient_data periods
  const { validPoints, contiguousSegments } = useMemo(() => {
    const pts: IndexedValidPoint[] = [];
    const segs: IndexedValidPoint[][] = [];
    let currentSeg: IndexedValidPoint[] = [];

    periods.forEach((per, idx) => {
      const val = per[metricKey];
      const isValidPeriod = (per.status === 'valid' || per.status === 'low_quality') && val != null;
      if (isValidPeriod) {
        const pt: IndexedValidPoint = { idx, period: per, value: val };
        pts.push(pt);
        currentSeg.push(pt);
      } else {
        if (currentSeg.length > 0) {
          segs.push(currentSeg);
          currentSeg = [];
        }
      }
    });
    if (currentSeg.length > 0) {
      segs.push(currentSeg);
    }
    return { validPoints: pts, contiguousSegments: segs };
  }, [periods, metricKey]);

  if (validPoints.length === 0) {
    return (
      <div className="bg-white border border-stone-200 rounded-xl p-6 text-center space-y-1 shadow-sm">
        <h3 className="text-base font-bold text-stone-900">{title}</h3>
        <p className="text-sm text-stone-500">هنوز داده‌ای ثبت نشده است</p>
      </div>
    );
  }

  const allVals = validPoints.map((p) => p.value);
  if (baselineValue != null) allVals.push(baselineValue);
  const lo = Math.min(minDomain, ...allVals) - 0.035;
  const hi = Math.max(maxDomain, ...allVals) + 0.035;
  const span = Math.max(0.1, hi - lo);

  const w = 820;
  const h = 246;
  const axisLeft = 54;
  const plotLeft = 92;
  const plotRight = w - 38;
  const padT = 30;
  const padB = 48;
  const totalSlots = Math.max(2, periods.length);

  const slotToX = (slotIdx: number) =>
    plotLeft +
    (periods.length === 1 ? (plotRight - plotLeft) / 2 : (slotIdx / (totalSlots - 1)) * (plotRight - plotLeft));
  const valToY = (v: number) => padT + (1 - (v - lo) / span) * (h - padT - padB);
  const baseY = baselineValue != null ? valToY(baselineValue) : null;

  const activePeriod =
    periods.find((p) => p.period_key === selectedPeriodKey) ||
    validPoints[validPoints.length - 1]?.period ||
    periods[periods.length - 1];

  const activeValue = activePeriod ? activePeriod[metricKey] : null;
  const activeDelta = activePeriod ? activePeriod[deltaKey] : null;
  const activeBadge = activePeriod
    ? PERIOD_STATUS_BADGE[activePeriod.status] || PERIOD_STATUS_BADGE.missing
    : PERIOD_STATUS_BADGE.missing;

  const baselineYearsText =
    baselineYears.length > 0 ? baselineYears.join('، ') : 'سال‌های اولیه پایش';

  return (
    <div className="bg-white border border-stone-200 rounded-xl p-5 space-y-3.5 shadow-sm">
      {/* Clean Chart Header + Explicit Value Type & Baseline Explanation */}
      <div className="flex flex-col lg:flex-row lg:items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-bold text-stone-900">{title}</h3>
            <span className="px-2.5 py-0.5 rounded-md bg-stone-100 border border-stone-200 text-[11px] font-semibold text-stone-700">
              نوع مقدار: میانه پیکسل‌های معتبر محدوده (Median)
            </span>
          </div>
          <p className="text-xs text-stone-600">
            محدوده: <strong>{areaName}</strong> — {description}
          </p>
        </div>

        {baselineValue != null && (
          <div className="px-3 py-1.5 rounded-lg bg-rose-50/80 text-rose-950 border border-rose-200 text-xs shrink-0">
            <div className="font-bold">
              خط مبنا ({shortName}): <span className="ltr-num font-mono">{baselineValue.toFixed(3)}</span>
            </div>
            <div className="text-[11px] text-rose-800 mt-0.5">
              میانه دوره مرجع ({baselineYearsText}){seasonFilter !== 'all' ? ' در همان فصل' : ''}
            </div>
          </div>
        )}
      </div>

      {/* Compact Visual Legend Distinguishing Valid Values, Baseline, Insufficient Data & Missing Data */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-stone-600 pt-0.5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full inline-block" style={{ backgroundColor: strokeColor }} />
            <span>مقدار معتبر دوره</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-4 h-0 border-t-2 border-dashed border-rose-600 inline-block" />
            <span>خط مبنا (مرجع مقایسه)</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-sm border-2 border-amber-600 bg-amber-100 inline-block rotate-45" />
            <span>داده ناکافی (پوشش ابر بالا)</span>
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="w-2.5 h-2.5 rounded-full border-2 border-stone-400 bg-white inline-block" />
            <span>داده مفقود (بدون تصویر)</span>
          </span>
        </div>
        <span className="text-stone-500">برای مشاهده شناسه‌ها و جزئیات، روی هر نقطه کلیک کنید.</span>
      </div>

      {/* Force dir="ltr" on SVG canvas so coordinates and Y-axis ticks never collide in RTL */}
      <div dir="ltr" className="w-full overflow-x-auto">
        <svg
          viewBox={`0 0 ${w} ${h}`}
          className="w-full min-w-[580px] h-60 bg-stone-50/70 rounded-lg border border-stone-200 select-none"
        >
          {/* Horizontal Y-Axis Gridlines */}
          {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
            const gv = lo + frac * span;
            const gy = valToY(gv);
            return (
              <g key={frac}>
                <line x1={axisLeft} y1={gy} x2={plotRight} y2={gy} stroke="#e7e5e4" strokeWidth="1" />
                <text x={axisLeft - 8} y={gy + 4} textAnchor="end" fontSize="11" fill="#57534e">
                  {gv.toFixed(2)}
                </text>
              </g>
            );
          })}

          {/* Baseline Reference Line + Non-overlapping Pill Label */}
          {baseY != null && baselineValue != null && (
            <g>
              <line
                x1={axisLeft}
                y1={baseY}
                x2={plotRight}
                y2={baseY}
                stroke="#dc2626"
                strokeWidth="1.6"
                strokeDasharray="6 4"
              />
              <rect
                x={axisLeft + 4}
                y={baseY - 17}
                width={82}
                height={14}
                rx={3}
                fill="#fff1f2"
                stroke="#fecdd3"
                strokeWidth="1"
              />
              <text x={axisLeft + 45} y={baseY - 7} textAnchor="middle" fontSize="9.5" fontWeight="600" fill="#be123c">
                خط مبنا: {baselineValue.toFixed(3)}
              </text>
            </g>
          )}

          {/* X-Axis Slots + Distinct Markers for Missing vs Insufficient Data */}
          {periods.map((per, idx) => {
            const x = slotToX(idx);
            const isMissing = per.status === 'missing';
            const isInsufficient = per.status === 'insufficient_data';
            const isSelected = activePeriod?.period_key === per.period_key;
            const bottomMarkerY = h - padB;

            return (
              <g
                key={per.period_key}
                className="cursor-pointer"
                onClick={() => onSelectPeriod(per)}
              >
                {isSelected && (
                  <rect
                    x={x - 22}
                    y={padT - 8}
                    width={44}
                    height={h - padT - 10}
                    rx={6}
                    fill="#15803d"
                    fillOpacity="0.07"
                  />
                )}

                {isMissing && (
                  <>
                    <line
                      x1={x}
                      y1={padT + 14}
                      x2={x}
                      y2={bottomMarkerY}
                      stroke="#a8a29e"
                      strokeWidth="1.3"
                      strokeDasharray="3 4"
                    />
                    <circle
                      cx={x}
                      cy={bottomMarkerY - 6}
                      r="4.5"
                      fill="#ffffff"
                      stroke="#78716c"
                      strokeWidth="1.8"
                    />
                    <text x={x} y={padT + 10} textAnchor="middle" fontSize="9.5" fill="#78716c">
                      داده مفقود
                    </text>
                  </>
                )}

                {isInsufficient && (
                  <>
                    <line
                      x1={x}
                      y1={padT + 14}
                      x2={x}
                      y2={bottomMarkerY}
                      stroke="#d97706"
                      strokeWidth="1.5"
                      strokeDasharray="2 3"
                    />
                    <rect
                      x={x - 4.5}
                      y={bottomMarkerY - 10.5}
                      width="9"
                      height="9"
                      fill="#fef3c7"
                      stroke="#d97706"
                      strokeWidth="1.8"
                      transform={`rotate(45 ${x} ${bottomMarkerY - 6})`}
                    />
                    <text x={x} y={padT + 10} textAnchor="middle" fontSize="9.5" fontWeight="600" fill="#b45309">
                      داده ناکافی
                    </text>
                  </>
                )}

                <text
                  x={x}
                  y={h - 14}
                  textAnchor="middle"
                  fontSize="10.5"
                  fontWeight={isSelected ? '700' : '400'}
                  fill={isSelected ? '#14532d' : '#292524'}
                >
                  {per.period_label_fa}
                </text>
              </g>
            );
          })}

          {/* Contiguous Valid Line Segments ONLY (never connects across missing/insufficient slots) */}
          {contiguousSegments.map((seg, sIdx) => {
            if (seg.length < 2) return null;
            const ptsStr = seg.map((pt) => `${slotToX(pt.idx)},${valToY(pt.value)}`).join(' ');
            return (
              <polyline
                key={`seg-${sIdx}`}
                fill="none"
                stroke={strokeColor}
                strokeWidth="2.8"
                strokeLinecap="round"
                strokeLinejoin="round"
                points={ptsStr}
              />
            );
          })}

          {/* Interactive Data Nodes */}
          {validPoints.map((pt) => {
            const cx = slotToX(pt.idx);
            const cy = valToY(pt.value);
            const belowBase = baselineValue != null && pt.value < baselineValue - 0.04;
            const isSelected = activePeriod?.period_key === pt.period.period_key;
            const nodeColor = belowBase ? '#e11d48' : strokeColor;

            return (
              <g
                key={pt.period.period_key}
                className="cursor-pointer"
                onClick={() => onSelectPeriod(pt.period)}
              >
                {isSelected && (
                  <circle
                    cx={cx}
                    cy={cy}
                    r="10"
                    fill={nodeColor}
                    fillOpacity="0.18"
                    stroke={nodeColor}
                    strokeWidth="1.5"
                  />
                )}
                <circle
                  cx={cx}
                  cy={cy}
                  r={isSelected ? '6.5' : '5.5'}
                  fill={nodeColor}
                  stroke="#ffffff"
                  strokeWidth="2"
                />
                <text
                  x={cx}
                  y={cy - 12}
                  textAnchor="middle"
                  fontSize="11"
                  fontWeight="bold"
                  fill={isSelected ? '#14532d' : '#1c1917'}
                >
                  {pt.value.toFixed(3)}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {/* Selected Point Inspection Panel: Exact Date(s), Scene ID(s), Scene Count & Valid Pixel % */}
      {activePeriod && (
        <div className="bg-stone-50 border border-stone-200 rounded-xl p-3.5 text-xs space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-stone-200">
            <div className="flex flex-wrap items-center gap-2">
              <Calendar className="w-4 h-4 text-forest-700" />
              <span className="font-bold text-stone-900 text-sm">اطلاعات نقطه انتخاب‌شده: {activePeriod.period_label_fa}</span>
              <span className={`px-2 py-0.5 rounded border text-[11px] font-semibold ${activeBadge.cls}`}>
                {activeBadge.label}
              </span>
            </div>
            <span className="text-stone-600 font-medium">
              {activePeriod.value_type_fa || 'میانه پیکسل‌های معتبر محدوده'}
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="bg-white p-2.5 rounded-lg border border-stone-200">
              <span className="text-stone-500 block">مقدار شاخص {shortName}</span>
              <div className="mt-1 flex flex-wrap items-baseline gap-1.5">
                <strong className="text-base font-bold text-stone-900 ltr-num font-mono">
                  {activeValue != null ? activeValue.toFixed(3) : '—'}
                </strong>
                {activeDelta != null && (
                  <span
                    className={`text-xs font-semibold ${
                      activeDelta <= -0.04
                        ? 'text-rose-700'
                        : activeDelta >= 0.04
                        ? 'text-emerald-700'
                        : 'text-stone-500'
                    }`}
                  >
                    (<span className="ltr-num font-mono">{activeDelta > 0 ? '+' : ''}{activeDelta.toFixed(3)}</span> نسبت به مبنا)
                  </span>
                )}
              </div>
            </div>

            <div className="bg-white p-2.5 rounded-lg border border-stone-200">
              <span className="text-stone-500 block">تعداد تصاویر دوره</span>
              <strong className="text-stone-900 mt-1 block">
                {activePeriod.valid_observations_count.toLocaleString('fa-IR')} تصویر معتبر
                {activePeriod.total_discovered_scenes > activePeriod.valid_observations_count
                  ? ` (از ${activePeriod.total_discovered_scenes.toLocaleString('fa-IR')} تصویر یافت‌شده)`
                  : ''}
              </strong>
            </div>

            <div className="bg-white p-2.5 rounded-lg border border-stone-200">
              <span className="text-stone-500 block">درصد پیکسل معتبر (بدون ابر)</span>
              <strong className="text-stone-900 mt-1 block">
                {activePeriod.mean_valid_pixel_percent != null
                  ? `${activePeriod.mean_valid_pixel_percent.toLocaleString('fa-IR')}٪`
                  : '—'}
                {activePeriod.mean_cloud_cover != null && (
                  <span className="text-stone-500 font-normal mr-1">
                    (ابر صحنه: {activePeriod.mean_cloud_cover.toLocaleString('fa-IR')}٪)
                  </span>
                )}
              </strong>
            </div>

            <div className="bg-white p-2.5 rounded-lg border border-stone-200">
              <span className="text-stone-500 block">تاریخ دقیق تصویربرداری</span>
              <div className="text-stone-900 font-semibold mt-1 leading-relaxed">
                {activePeriod.observation_dates && activePeriod.observation_dates.length > 0
                  ? activePeriod.observation_dates
                      .map((d) => `${formatJalaliDate(d)} (${d})`)
                      .join(' ، ')
                  : 'بدون تصویر ثبت‌شده'}
              </div>
            </div>
          </div>

          {activePeriod.scene_product_ids && activePeriod.scene_product_ids.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
              <span className="text-stone-500 font-semibold">شناسه صحنه Sentinel-2:</span>
              {activePeriod.scene_product_ids.map((pid) => (
                <span
                  key={pid}
                  className="px-2 py-0.5 rounded bg-white border border-stone-200 ltr-num font-mono text-[11px] text-stone-700"
                >
                  {pid}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};

export const TimelinePage: React.FC = () => {
  const { canManageData } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const [areaId, setAreaId] = useState<string>(searchParams.get('areaId') || '');
  const [seasonFilter, setSeasonFilter] = useState<string>('summer');
  const [activeMetric, setActiveMetric] = useState<ChartMetricTab>('NDVI');
  const [dateFrom, setDateFrom] = useState<string>('2018-01-01');
  const [dateTo, setDateTo] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [selectedBaselineYears, setSelectedBaselineYears] = useState<number[]>([]);
  const [selectedPeriodKey, setSelectedPeriodKey] = useState<string>('');
  const [selectedObs, setSelectedObs] = useState<TimelineObservationPoint | null>(null);
  const [previewLayer, setPreviewLayer] = useState<'RGB' | 'NDVI' | 'NDMI'>('RGB');

  const [periodAKey, setPeriodAKey] = useState<string>('');
  const [periodBKey, setPeriodBKey] = useState<string>('');

  // Inline Change-Detection Runner (inside DetailsDisclosure)
  const [baselineFrom, setBaselineFrom] = useState('2019-01-01');
  const [baselineTo, setBaselineTo] = useState('2021-12-31');
  const [compFrom, setCompFrom] = useState('2024-01-01');
  const [compTo, setCompTo] = useState(() => new Date().toISOString().slice(0, 10));
  const [analysisFeedback, setAnalysisFeedback] = useState<string | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);

  const token = getStoredToken() || '';

  const areasQuery = useQuery({
    queryKey: ['all-areas'],
    queryFn: () => apiRequest<Area[]>('/projects/areas/all'),
  });

  useEffect(() => {
    const list = areasQuery.data || [];
    if (!areaId && list.length > 0) {
      const preferred = list.find((a) => (a.processed_scenes_count || 0) > 0) || list[0];
      setAreaId(String(preferred.id));
    }
  }, [areasQuery.data, areaId]);

  const baselineParam = selectedBaselineYears.length > 0 ? selectedBaselineYears.join(',') : '';

  const timelineQuery = useQuery({
    queryKey: ['area-timeline', areaId, dateFrom, dateTo, seasonFilter, baselineParam],
    queryFn: () => {
      const sp = new URLSearchParams();
      if (dateFrom) sp.set('date_from', dateFrom);
      if (dateTo) sp.set('date_to', dateTo);
      sp.set('season_filter', seasonFilter);
      if (baselineParam) sp.set('baseline_years', baselineParam);
      return apiRequest<AreaTimelineResponse>(`/timeline/areas/${areaId}?${sp.toString()}`);
    },
    enabled: Boolean(areaId),
  });

  const tl = timelineQuery.data;

  useEffect(() => {
    if (!tl) return;
    const procObs = tl.observations.filter((o) => o.is_processed);
    if (procObs.length > 0 && (!selectedObs || !procObs.some((o) => o.scene_id === selectedObs.scene_id))) {
      setSelectedObs(procObs[procObs.length - 1]);
    } else if (procObs.length === 0) {
      setSelectedObs(null);
    }

    const validPeriods = tl.aggregated_periods.filter((p) => p.status === 'valid' || p.status === 'low_quality');
    if (validPeriods.length > 0) {
      if (!selectedPeriodKey || !tl.aggregated_periods.some((p) => p.period_key === selectedPeriodKey)) {
        setSelectedPeriodKey(validPeriods[validPeriods.length - 1].period_key);
      }
    }
    if (validPeriods.length >= 2) {
      if (!periodAKey || !validPeriods.some((p) => p.period_key === periodAKey)) {
        setPeriodAKey(validPeriods[0].period_key);
      }
      if (!periodBKey || !validPeriods.some((p) => p.period_key === periodBKey)) {
        setPeriodBKey(validPeriods[validPeriods.length - 1].period_key);
      }
    }
  }, [tl, selectedObs, selectedPeriodKey, periodAKey, periodBKey]);

  const handleSelectChartPeriod = (per: TimelineAggregatedPeriod) => {
    setSelectedPeriodKey(per.period_key);
    if (per.representative_scene_id && tl) {
      const matchObs = tl.observations.find((o) => o.scene_id === per.representative_scene_id);
      if (matchObs) {
        setSelectedObs(matchObs);
      }
    }
  };

  const availableProcessedYears = useMemo(() => {
    if (!tl) return [];
    const s = new Set<number>();
    tl.observations.forEach((o) => {
      if (o.is_processed) s.add(Number(o.acquisition_date.slice(0, 4)));
    });
    return Array.from(s).sort((a, b) => a - b);
  }, [tl]);

  const runAnomalyDetectionMutation = useMutation({
    mutationFn: async () => {
      if (!tl) throw new Error('محدوده انتخاب نشده است.');
      return apiRequest<AnalysisRun>('/analyses/satellite', {
        method: 'POST',
        body: JSON.stringify({
          project_id: tl.project_id,
          area_id: tl.area_id,
          indices: ['NDVI', 'NDMI', 'NDRE'],
          baseline_date_from: baselineFrom,
          baseline_date_to: baselineTo,
          comparison_date_from: compFrom,
          comparison_date_to: compTo,
          same_season_only: true,
          ndvi_drop_threshold: -0.05,
          ndmi_drop_threshold: -0.05,
          ndre_drop_threshold: -0.04,
          min_patch_area_ha: 0.12,
        }),
      });
    },
    onSuccess: (run) => {
      setAnalysisError(null);
      setAnalysisFeedback(
        `شناسایی تغییرات غیرعادی با موفقیت ثبت شد (وضعیت: ${JOB_STATUS_LABELS[run.status] || run.status}). نتایج در بخش «پهنه‌های مشکوک» قابل مشاهده است.`,
      );
      void queryClient.invalidateQueries({ queryKey: ['anomalies-paginated'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] });
      void queryClient.invalidateQueries({ queryKey: ['map-layers'] });
    },
    onError: (err) => {
      setAnalysisError(err instanceof Error ? err.message : 'خطا در اجرای تحلیل تغییرات');
    },
  });

  if (areasQuery.isLoading) return <LoadingState message="در حال بارگذاری اطلاعات محدوده‌ها..." />;
  if (areasQuery.isError) {
    return (
      <ErrorState
        message={areasQuery.error instanceof Error ? areasQuery.error.message : 'خطا در دریافت محدوده‌ها'}
        onRetry={() => void areasQuery.refetch()}
      />
    );
  }

  const areas = areasQuery.data || [];
  const meta = METRIC_META[activeMetric];
  const periodA = tl?.aggregated_periods.find((p) => p.period_key === periodAKey) || null;
  const periodB = tl?.aggregated_periods.find((p) => p.period_key === periodBKey) || null;

  const getPreviewProductId = (obs: TimelineObservationPoint): number | null => {
    if (previewLayer === 'RGB') return obs.rgb_product_id ?? null;
    if (previewLayer === 'NDVI') return obs.ndvi_product_id ?? null;
    return obs.ndmi_product_id ?? null;
  };

  const toggleBaselineYear = (yr: number) => {
    const activeBase = selectedBaselineYears.length > 0 ? selectedBaselineYears : tl?.baseline_years || [];
    if (activeBase.includes(yr)) {
      setSelectedBaselineYears(activeBase.filter((y) => y !== yr));
    } else {
      setSelectedBaselineYears([...activeBase, yr].sort((a, b) => a - b));
    }
  };

  return (
    <div className="space-y-5">
      <PageHeader
        title="تحلیل زمانی"
        subtitle="مشاهده روند تغییرات شاخص‌های پوشش گیاهی در شرایط فصلی مشابه و مقایسه دوره‌ها"
        actions={
          areaId ? (
            <Link
              to={`/map?areaId=${areaId}`}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-xs bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg"
            >
              <MapIcon className="w-4 h-4" />
              <span>مشاهده روی نقشه پایش</span>
            </Link>
          ) : undefined
        }
      />

      {analysisFeedback && <SuccessBanner message={analysisFeedback} onClose={() => setAnalysisFeedback(null)} />}

      {areas.length === 0 ? (
        <EmptyState description="برای مشاهده تحلیل زمانی، ابتدا یک محدوده جنگلی ثبت کنید و تصاویر آن را دریافت نمایید." />
      ) : (
        <>
          {/* Clean Top Selection Bar: Area, Metric Index, Season */}
          <div className="bg-white border border-stone-200 rounded-xl p-4 space-y-3 text-sm shadow-sm">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">محدوده جنگلی انتخابی</label>
                <select
                  value={areaId}
                  onChange={(e) => {
                    setAreaId(e.target.value);
                    setSelectedBaselineYears([]);
                    setSelectedPeriodKey('');
                    setSearchParams(e.target.value ? { areaId: e.target.value } : {});
                  }}
                  className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
                >
                  {areas.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} ({(a.processed_scenes_count || 0).toLocaleString('fa-IR')} تصویر آماده)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">شاخص پوشش گیاهی</label>
                <div className="grid grid-cols-3 gap-1.5 bg-stone-100 p-1 rounded-lg">
                  {(
                    [
                      ['NDVI', 'سبزینگی'],
                      ['NDMI', 'رطوبت'],
                      ['NDRE', 'شادابی برگ'],
                    ] as const
                  ).map(([code, label]) => (
                    <button
                      key={code}
                      type="button"
                      onClick={() => setActiveMetric(code)}
                      className={`py-1.5 px-2 rounded-md text-xs font-semibold transition-colors ${
                        activeMetric === code ? 'bg-forest-800 text-white shadow-sm' : 'text-stone-700 hover:bg-stone-200'
                      }`}
                    >
                      {label} ({code})
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold text-stone-600 mb-1.5">فصل مقایسه سال‌ها</label>
                <select
                  value={seasonFilter}
                  onChange={(e) => {
                    setSeasonFilter(e.target.value);
                    setSelectedPeriodKey('');
                  }}
                  className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
                >
                  {SEASON_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value}>
                      {opt.label}
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {seasonFilter === 'all' && (
              <div className="px-3.5 py-2 rounded-lg bg-amber-50 border border-amber-200 text-xs text-amber-950 flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Info className="w-4 h-4 text-amber-700 shrink-0" />
                  <span>
                    برای حذف اثر تغییرات طبیعی فصلی پوشش بلوط، مقایسه سال‌ها در شرایط فصلی مشابه (مانند تابستان هر سال) توصیه می‌شود.
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setSeasonFilter('summer')}
                  className="px-2.5 py-1 rounded-md bg-white border border-amber-300 font-semibold text-amber-950 hover:bg-amber-100"
                >
                  بازگشت به مقایسه تابستان‌ها
                </button>
              </div>
            )}
          </div>

          {timelineQuery.isLoading ? (
            <LoadingState message="در حال آماده‌سازی نمودار تغییرات زمانی..." />
          ) : timelineQuery.isError || !tl ? (
            <ErrorState
              message={timelineQuery.error instanceof Error ? timelineQuery.error.message : 'خطا در دریافت داده‌های زمانی'}
              onRetry={() => void timelineQuery.refetch()}
            />
          ) : tl.total_processed_scenes === 0 ? (
            <EmptyState
              description={
                tl.data_availability_message ||
                'برای این محدوده هنوز تصویر ماهواره‌ای پردازش‌شده‌ای وجود ندارد.'
              }
              action={
                <Link
                  to={`/satellite?areaId=${tl.area_id}`}
                  className="px-4 py-2 bg-forest-800 text-white text-sm font-semibold rounded-lg"
                >
                  دریافت و پردازش تصاویر Sentinel-2
                </Link>
              }
            />
          ) : (
            <>
              {/* Single Focused, Clean Time-Series Chart with Segment-Breaking & Point Inspection */}
              <ReadableTimeSeriesChart
                title={meta.title}
                shortName={meta.shortName}
                description={meta.description}
                areaName={tl.area_name}
                periods={tl.aggregated_periods}
                metricKey={meta.key}
                deltaKey={meta.deltaKey}
                baselineValue={tl.baseline_summary[activeMetric]}
                baselineYears={tl.baseline_years}
                seasonFilter={seasonFilter}
                strokeColor={meta.color}
                minDomain={meta.minDomain}
                maxDomain={meta.maxDomain}
                selectedPeriodKey={selectedPeriodKey}
                onSelectPeriod={handleSelectChartPeriod}
              />

              {/* Two-Period Direct Comparison + Selected Date Preview */}
              <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
                {periodA && periodB && (
                  <div className="lg:col-span-2 bg-white border border-stone-200 rounded-xl p-5 space-y-4 text-sm shadow-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-stone-200">
                      <h3 className="text-base font-bold text-stone-900 flex items-center gap-2">
                        <ArrowLeftRight className="w-4 h-4 text-forest-700" />
                        <span>مقایسه خلاصه دو دوره زمانی</span>
                      </h3>
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <select
                          value={periodAKey}
                          onChange={(e) => setPeriodAKey(e.target.value)}
                          className="px-3 py-1.5 border border-stone-300 rounded-lg bg-white"
                        >
                          {tl.aggregated_periods
                            .filter((p) => p.ndvi_median != null)
                            .map((p) => (
                              <option key={p.period_key} value={p.period_key}>
                                دوره اول: {p.period_label_fa}
                              </option>
                            ))}
                        </select>
                        <span>در برابر</span>
                        <select
                          value={periodBKey}
                          onChange={(e) => setPeriodBKey(e.target.value)}
                          className="px-3 py-1.5 border border-stone-300 rounded-lg bg-white"
                        >
                          {tl.aggregated_periods
                            .filter((p) => p.ndvi_median != null)
                            .map((p) => (
                              <option key={p.period_key} value={p.period_key}>
                                دوره دوم: {p.period_label_fa}
                              </option>
                            ))}
                        </select>
                      </div>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
                      {(
                        [
                          ['سبزینگی (NDVI)', periodA.ndvi_median, periodB.ndvi_median],
                          ['رطوبت پوشش (NDMI)', periodA.ndmi_median, periodB.ndmi_median],
                          ['شادابی برگ (NDRE)', periodA.ndre_median, periodB.ndre_median],
                        ] as const
                      ).map(([lbl, v1, v2]) => {
                        const diff = v1 != null && v2 != null ? v2 - v1 : null;
                        return (
                          <div key={lbl} className="p-3.5 rounded-lg bg-stone-50 border border-stone-200">
                            <div className="font-semibold text-stone-700">{lbl}</div>
                            <div className="mt-2 flex items-baseline justify-between ltr-num font-mono">
                              <span className="text-stone-600">
                                {v1?.toFixed(3) ?? '—'} → {v2?.toFixed(3) ?? '—'}
                              </span>
                              <span
                                className={`text-sm font-bold ${
                                  diff == null
                                    ? 'text-stone-400'
                                    : diff <= -0.04
                                    ? 'text-rose-700'
                                    : diff >= 0.04
                                    ? 'text-emerald-700'
                                    : 'text-stone-800'
                                }`}
                              >
                                {diff != null ? `${diff > 0 ? '+' : ''}${diff.toFixed(3)}` : '—'}
                              </span>
                            </div>
                          </div>
                        );
                      })}
                    </div>

                    {/* Processed Dates Selector */}
                    <div className="pt-2">
                      <span className="text-xs font-semibold text-stone-600 block mb-2">
                        انتخاب تاریخ تک‌تصویر برای پیش‌نمایش کنار صفحه:
                      </span>
                      <div className="flex flex-wrap gap-1.5">
                        {tl.observations
                          .filter((o) => o.is_processed)
                          .map((ob) => {
                            const active = selectedObs?.scene_id === ob.scene_id;
                            return (
                              <button
                                key={ob.scene_id}
                                type="button"
                                onClick={() => setSelectedObs(ob)}
                                className={`px-2.5 py-1.5 rounded-lg border text-xs font-medium transition-colors ${
                                  active
                                    ? 'bg-forest-800 text-white border-forest-800'
                                    : 'bg-white text-stone-700 border-stone-300 hover:bg-stone-50'
                                }`}
                              >
                                {formatJalaliDate(ob.acquisition_date)}
                              </button>
                            );
                          })}
                      </div>
                    </div>
                  </div>
                )}

                {/* Selected Date Visual Preview */}
                <div className="bg-white border border-stone-200 rounded-xl p-5 flex flex-col justify-between text-xs space-y-3 shadow-sm">
                  {selectedObs ? (
                    <>
                      <div className="space-y-2.5">
                        <div className="flex items-center justify-between pb-2.5 border-b border-stone-200">
                          <div>
                            <span className="text-stone-500 block">پیش‌نمایش تصویر واقعی</span>
                            <h3 className="text-sm font-bold text-stone-900 mt-0.5">
                              {formatJalaliDate(selectedObs.acquisition_date)}{' '}
                              <span className="text-xs font-normal text-stone-500 ltr-num font-mono">
                                ({selectedObs.acquisition_date})
                              </span>
                            </h3>
                          </div>
                          <Link
                            to={`/map?areaId=${tl.area_id}&sceneId=${selectedObs.scene_id}`}
                            className="inline-flex items-center gap-1 text-forest-800 hover:underline font-semibold"
                          >
                            <Eye className="w-3.5 h-3.5" />
                            <span>بازکردن در نقشه</span>
                          </Link>
                        </div>

                        <div className="flex gap-1.5">
                          {(
                            [
                              ['RGB', 'تصویر واقعی'],
                              ['NDVI', 'سبزینگی'],
                              ['NDMI', 'رطوبت'],
                            ] as const
                          ).map(([lt, lbl]) => (
                            <button
                              key={lt}
                              type="button"
                              onClick={() => setPreviewLayer(lt)}
                              className={`px-2.5 py-1 rounded-md border font-medium ${
                                previewLayer === lt
                                  ? 'bg-forest-800 text-white border-forest-800'
                                  : 'bg-stone-50 text-stone-700 border-stone-200'
                              }`}
                            >
                              {lbl}
                            </button>
                          ))}
                        </div>

                        <div className="h-44 rounded-lg border border-stone-200 bg-stone-100 flex items-center justify-center overflow-hidden p-1">
                          {getPreviewProductId(selectedObs) ? (
                            <img
                              src={`${API_BASE}/rasters/${getPreviewProductId(selectedObs)}/preview.png?max_dim=480&token=${encodeURIComponent(token)}`}
                              alt={`تصویر ${selectedObs.acquisition_date}`}
                              className="max-h-full max-w-full object-contain rounded"
                            />
                          ) : (
                            <span className="text-stone-500">تصویر این شاخص موجود نیست</span>
                          )}
                        </div>
                      </div>

                      <div className="space-y-1 pt-2 border-t border-stone-100 text-stone-600">
                        <div className="flex items-center justify-between">
                          <span>پوشش ابر صحنه: {selectedObs.cloud_cover_scene.toFixed(0)}٪</span>
                          <span>پیکسل معتبر محدوده: {selectedObs.valid_pixel_percent?.toFixed(0) ?? '—'}٪</span>
                        </div>
                        <div
                          className="text-[10px] text-stone-500 ltr-num font-mono truncate"
                          title={selectedObs.product_id}
                        >
                          {selectedObs.product_id}
                        </div>
                      </div>
                    </>
                  ) : (
                    <div className="my-auto text-center text-stone-500 py-10">تاریخی انتخاب نشده است.</div>
                  )}
                </div>
              </div>

              {/* Progressive Disclosure: Run Change Detection, Baseline Configuration & Detailed Period Table */}
              <DetailsDisclosure title="جزئیات بیشتر، تنظیم سال‌های خط مبنا و شناسایی پهنه‌های مشکوک">
                <div className="space-y-5 text-xs">
                  {/* Baseline & Date Range Controls */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 items-end">
                    <div>
                      <label className="block font-semibold text-stone-700 mb-1">نمایش نمودار از تاریخ</label>
                      <input
                        type="date"
                        value={dateFrom}
                        onChange={(e) => setDateFrom(e.target.value)}
                        className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg ltr-num"
                      />
                    </div>
                    <div>
                      <label className="block font-semibold text-stone-700 mb-1">تا تاریخ</label>
                      <input
                        type="date"
                        value={dateTo}
                        onChange={(e) => setDateTo(e.target.value)}
                        className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg ltr-num"
                      />
                    </div>
                    <div className="sm:col-span-2">
                      <span className="block font-semibold text-stone-700 mb-1">سال‌های مرجع محاسبه خط مبنا:</span>
                      <div className="flex flex-wrap gap-1.5">
                        {availableProcessedYears.map((yr) => {
                          const activeList =
                            selectedBaselineYears.length > 0 ? selectedBaselineYears : tl.baseline_years;
                          const isBase = activeList.includes(yr);
                          return (
                            <button
                              key={yr}
                              type="button"
                              onClick={() => toggleBaselineYear(yr)}
                              className={`px-2.5 py-1 rounded-md border ltr-num font-mono ${
                                isBase
                                  ? 'bg-rose-50 text-rose-900 border-rose-300 font-bold'
                                  : 'bg-stone-50 text-stone-600 border-stone-200'
                              }`}
                            >
                              {yr}
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  </div>

                  {/* Run New Change Detection */}
                  {canManageData && tl.total_processed_scenes >= 2 && (
                    <div className="p-4 bg-stone-50 border border-stone-200 rounded-lg space-y-3">
                      <div className="font-bold text-stone-900">اجرای شناسایی تغییرات غیرعادی پوشش گیاهی</div>
                      {analysisError && (
                        <div className="p-2 bg-rose-50 border border-rose-200 text-rose-800 rounded">{analysisError}</div>
                      )}
                      <div className="grid grid-cols-1 sm:grid-cols-5 gap-3 items-end">
                        <div>
                          <label className="block font-semibold mb-1">شروع دوره مبنای مقایسه</label>
                          <input
                            type="date"
                            value={baselineFrom}
                            onChange={(e) => setBaselineFrom(e.target.value)}
                            className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white ltr-num"
                          />
                        </div>
                        <div>
                          <label className="block font-semibold mb-1">پایان دوره مبنای مقایسه</label>
                          <input
                            type="date"
                            value={baselineTo}
                            onChange={(e) => setBaselineTo(e.target.value)}
                            className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white ltr-num"
                          />
                        </div>
                        <div>
                          <label className="block font-semibold mb-1">شروع دوره بررسی جدید</label>
                          <input
                            type="date"
                            value={compFrom}
                            onChange={(e) => setCompFrom(e.target.value)}
                            className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white ltr-num"
                          />
                        </div>
                        <div>
                          <label className="block font-semibold mb-1">پایان دوره بررسی جدید</label>
                          <input
                            type="date"
                            value={compTo}
                            onChange={(e) => setCompTo(e.target.value)}
                            className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white ltr-num"
                          />
                        </div>
                        <button
                          type="button"
                          disabled={runAnomalyDetectionMutation.isPending}
                          onClick={() => runAnomalyDetectionMutation.mutate()}
                          className="inline-flex items-center justify-center gap-1.5 px-3.5 py-2 bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg disabled:opacity-50"
                        >
                          <Play className="w-3.5 h-3.5" />
                          <span>{runAnomalyDetectionMutation.isPending ? 'در حال اجرا...' : 'اجرای شناسایی تغییرات'}</span>
                        </button>
                      </div>
                    </div>
                  )}

                  {/* Detailed Period Table */}
                  <div className="overflow-x-auto border border-stone-200 rounded-lg">
                    <table className="w-full text-right">
                      <thead className="bg-stone-50 text-stone-600 border-b border-stone-200">
                        <tr>
                          <th className="px-3.5 py-2.5 font-semibold">دوره زمانی</th>
                          <th className="px-3.5 py-2.5 font-semibold">وضعیت داده</th>
                          <th className="px-3.5 py-2.5 font-semibold">تعداد تصویر معتبر</th>
                          <th className="px-3.5 py-2.5 font-semibold">درصد پیکسل معتبر</th>
                          <th className="px-3.5 py-2.5 font-semibold">سبزینگی (NDVI)</th>
                          <th className="px-3.5 py-2.5 font-semibold">رطوبت (NDMI)</th>
                          <th className="px-3.5 py-2.5 font-semibold">توضیح</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-stone-100">
                        {tl.aggregated_periods.map((per) => {
                          const badge = PERIOD_STATUS_BADGE[per.status] || PERIOD_STATUS_BADGE.missing;
                          return (
                            <tr
                              key={per.period_key}
                              onClick={() => handleSelectChartPeriod(per)}
                              className="hover:bg-stone-50 cursor-pointer"
                            >
                              <td className="px-3.5 py-2.5 font-bold text-stone-900">{per.period_label_fa}</td>
                              <td className="px-3.5 py-2.5">
                                <span className={`px-2 py-0.5 rounded border text-[11px] font-medium ${badge.cls}`}>
                                  {badge.label}
                                </span>
                              </td>
                              <td className="px-3.5 py-2.5">
                                {per.valid_observations_count.toLocaleString('fa-IR')} از{' '}
                                {per.total_discovered_scenes.toLocaleString('fa-IR')}
                              </td>
                              <td className="px-3.5 py-2.5">
                                {per.mean_valid_pixel_percent != null
                                  ? `${per.mean_valid_pixel_percent.toLocaleString('fa-IR')}٪`
                                  : '—'}
                              </td>
                              <td className="px-3.5 py-2.5 ltr-num font-mono">
                                {per.ndvi_median != null ? per.ndvi_median.toFixed(3) : '—'}
                              </td>
                              <td className="px-3.5 py-2.5 ltr-num font-mono">
                                {per.ndmi_median != null ? per.ndmi_median.toFixed(3) : '—'}
                              </td>
                              <td className="px-3.5 py-2.5 text-stone-600">{per.quality_note_fa}</td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </div>
              </DetailsDisclosure>
            </>
          )}
        </>
      )}
    </div>
  );
};
