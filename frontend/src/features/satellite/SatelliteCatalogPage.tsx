import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import {
  CheckCircle2,
  Cloud,
  DownloadCloud,
  FolderKanban,
  Loader2,
  Map as MapIcon,
  ScanSearch,
  Search,
  Upload,
  XCircle,
} from 'lucide-react';
import { apiRequest } from '../../services/apiClient';
import type {
  AnalysisRun,
  Area,
  SatelliteProcessJob,
  SatelliteScene,
  SatelliteSearchResponse,
} from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import { ConnectionStatusBanner } from '../dashboard/DashboardPage';
import {
  DetailsDisclosure,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  SuccessBanner,
} from '../../components/ui/StateViews';
import {
  formatJalaliDate,
  formatJalaliDateTime,
  JOB_STATUS_LABELS,
  SCENE_DOWNLOAD_STATUS_LABELS,
} from '../../utils/labels';

const SEASON_PRESETS: { key: string; label: string; months: number[] | null }[] = [
  { key: 'all', label: 'همه ماه‌های سال', months: null },
  { key: 'spring', label: 'بهار (فروردین تا خرداد)', months: [3, 4, 5] },
  { key: 'summer', label: 'تابستان (تیر تا شهریور)', months: [6, 7, 8] },
  { key: 'autumn', label: 'پاییز (مهر تا آذر)', months: [9, 10, 11] },
  { key: 'winter', label: 'زمستان (دی تا اسفند)', months: [12, 1, 2] },
];

export const SatelliteCatalogPage: React.FC = () => {
  const { canManageData } = useAuth();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();

  const [areaId, setAreaId] = useState<string>(searchParams.get('areaId') || '');
  const [dateFrom, setDateFrom] = useState<string>('2018-01-01');
  const [dateTo, setDateTo] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [seasonKey, setSeasonKey] = useState<string>('summer');
  const [maxCloudCover, setMaxCloudCover] = useState<string>('25');

  // Advanced options inside DetailsDisclosure
  const [minAoiCoverage, setMinAoiCoverage] = useState<string>('70');
  const [productIdQuery, setProductIdQuery] = useState<string>('');
  const [samplingMode, setSamplingMode] = useState<'multi_year_balanced' | 'latest'>('multi_year_balanced');
  const [limit, setLimit] = useState<string>('32');
  const [selectedSceneIds, setSelectedSceneIds] = useState<number[]>([]);
  const [selectedIndices, setSelectedIndices] = useState<string[]>([
    'RGB',
    'FALSE_COLOR',
    'NDVI',
    'NDMI',
    'NDRE',
  ]);
  const [cloudMaskEnabled, setCloudMaskEnabled] = useState(true);
  const [forceReprocess, setForceReprocess] = useState(false);

  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const areasQuery = useQuery({
    queryKey: ['all-areas'],
    queryFn: () => apiRequest<Area[]>('/projects/areas/all'),
  });

  useEffect(() => {
    const list = areasQuery.data || [];
    if (list.length === 0) {
      setAreaId('');
      return;
    }
    const currentExists = list.some((a) => String(a.id) === areaId);
    if (!areaId || !currentExists) {
      setAreaId(String(list[0].id));
      if (list[0].monitoring_start_date) {
        setDateFrom(list[0].monitoring_start_date);
      }
    }
  }, [areasQuery.data, areaId]);

  const activeArea = useMemo(
    () => (areasQuery.data || []).find((a) => String(a.id) === areaId) || null,
    [areasQuery.data, areaId],
  );

  const scenesQuery = useQuery({
    queryKey: ['satellite-scenes', areaId],
    queryFn: () => apiRequest<SatelliteScene[]>(`/satellite/scenes?area_id=${areaId}`),
    enabled: Boolean(areaId),
    refetchInterval: (q) => {
      const list = q.state.data || [];
      return list.some((s) => s.download_status === 'queued' || s.download_status === 'downloading')
        ? 2500
        : false;
    },
  });

  const jobsQuery = useQuery({
    queryKey: ['satellite-jobs', areaId],
    queryFn: () => apiRequest<SatelliteProcessJob[]>(`/satellite/jobs?area_id=${areaId}`),
    enabled: Boolean(areaId),
    refetchInterval: (q) => {
      const list = q.state.data || [];
      return list.some((j) => ['queued', 'downloading', 'processing'].includes(j.status)) ? 2000 : false;
    },
  });

  const searchMutation = useMutation({
    mutationFn: async () => {
      if (!areaId) throw new Error('لطفاً ابتدا محدوده جنگلی را انتخاب کنید.');
      const preset = SEASON_PRESETS.find((s) => s.key === seasonKey);
      return apiRequest<SatelliteSearchResponse>('/satellite/search', {
        method: 'POST',
        body: JSON.stringify({
          area_id: Number(areaId),
          date_from: dateFrom || '2018-01-01',
          date_to: dateTo || undefined,
          months: preset?.months || undefined,
          max_cloud_cover: Number(maxCloudCover),
          min_aoi_coverage: Number(minAoiCoverage),
          product_id_query: productIdQuery.trim() || undefined,
          sampling_mode: samplingMode,
          limit: Number(limit),
          persist_results: true,
        }),
      });
    },
    onSuccess: (res) => {
      setErrorMsg(null);
      setFeedback(
        `جست‌وجو انجام شد و ${res.saved_scenes_count.toLocaleString('fa-IR')} تصویر معتبر Sentinel-2 برای این محدوده ثبت گردید.`,
      );
      void queryClient.invalidateQueries({ queryKey: ['satellite-scenes', areaId] });
      void queryClient.invalidateQueries({ queryKey: ['all-areas'] });
      void queryClient.invalidateQueries({ queryKey: ['satellite-provider-status'] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof Error ? err.message : 'خطا در اتصال به سرویس ماهواره‌ای کوپرنیکوس');
    },
  });

  const processMutation = useMutation({
    mutationFn: async () => {
      if (!areaId) throw new Error('محدوده جنگلی انتخاب نشده است.');
      if (selectedSceneIds.length === 0) throw new Error('حداقل یک تاریخ تصویر را از جدول انتخاب کنید.');
      return apiRequest<SatelliteProcessJob>('/satellite/jobs', {
        method: 'POST',
        body: JSON.stringify({
          area_id: Number(areaId),
          scene_ids: selectedSceneIds,
          indices: selectedIndices,
          cloud_mask_enabled: cloudMaskEnabled,
          resampling_method: 'bilinear',
          force_reprocess: forceReprocess,
        }),
      });
    },
    onSuccess: (job) => {
      setErrorMsg(null);
      setFeedback(
        `دریافت و آماده‌سازی ${job.scene_ids_json.length.toLocaleString('fa-IR')} تصویر ماهواره‌ای آغاز شد. پس از تکمیل، پهنه‌های مشکوک نیز به‌طور خودکار شناسایی و در نقشه پایش ترسیم می‌شوند.`,
      );
      setSelectedSceneIds([]);
      void queryClient.invalidateQueries({ queryKey: ['satellite-jobs', areaId] });
      void queryClient.invalidateQueries({ queryKey: ['satellite-scenes', areaId] });
      void queryClient.invalidateQueries({ queryKey: ['all-areas'] });
      void queryClient.invalidateQueries({ queryKey: ['satellite-provider-status'] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof Error ? err.message : 'خطا در شروع دریافت و پردازش تصویر');
    },
  });

  const autoDetectMutation = useMutation({
    mutationFn: async () => {
      if (!areaId) throw new Error('محدوده جنگلی انتخاب نشده است.');
      return apiRequest<AnalysisRun>(`/analyses/areas/${areaId}/auto-detect`, {
        method: 'POST',
      });
    },
    onSuccess: (run) => {
      const cnt = Number(run.summary_json?.detected_anomalies_count ?? 0);
      setErrorMsg(null);
      setFeedback(
        cnt > 0
          ? `شناسایی پهنه‌های مشکوک با تحلیل شاخص‌های NDVI، NDMI و NDRE انجام شد و ${cnt.toLocaleString('fa-IR')} پهنه مشکوک برای این محدوده در نقشه پایش ترسیم گردید.`
          : 'تحلیل شاخص‌های ماهواره‌ای انجام شد و هیچ پهنه مشکوکی با افت معنادار پوشش گیاهی در این محدوده مشاهده نگردید.',
      );
      void queryClient.invalidateQueries({ queryKey: ['map-layers'] });
      void queryClient.invalidateQueries({ queryKey: ['anomalies-paginated'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof Error ? err.message : 'خطا در شناسایی پهنه‌های مشکوک');
    },
  });

  const cancelJobMutation = useMutation({
    mutationFn: (jobCode: string) =>
      apiRequest<SatelliteProcessJob>(`/satellite/jobs/${jobCode}/cancel`, { method: 'POST' }),
    onSuccess: () => {
      setFeedback('پردازش لغو شد.');
      void queryClient.invalidateQueries({ queryKey: ['satellite-jobs', areaId] });
    },
  });

  const toggleScene = (id: number) => {
    setSelectedSceneIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const toggleIndexOption = (idxName: string) => {
    setSelectedIndices((prev) =>
      prev.includes(idxName) ? prev.filter((x) => x !== idxName) : [...prev, idxName],
    );
  };

  if (areasQuery.isLoading) return <LoadingState message="در حال بارگذاری اطلاعات تصاویر و محدوده‌ها..." />;
  if (areasQuery.isError) {
    return (
      <ErrorState
        message={areasQuery.error instanceof Error ? areasQuery.error.message : 'خطا در دریافت محدوده‌ها'}
        onRetry={() => void areasQuery.refetch()}
      />
    );
  }

  const areas = areasQuery.data || [];
  const scenes = scenesQuery.data || [];
  const jobs = jobsQuery.data || [];
  const activeJobs = jobs.filter((j) => ['queued', 'downloading', 'processing'].includes(j.status));

  return (
    <div className="space-y-5">
      <PageHeader
        title="داده‌ها و تصاویر"
        subtitle="جست‌وجو، دریافت و آماده‌سازی تصاویر واقعی Sentinel-2 و مدیریت محدوده‌های پایش"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Link
              to="/projects"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white hover:bg-stone-50 font-semibold rounded-lg"
            >
              <FolderKanban className="w-3.5 h-3.5 text-forest-700" />
              <span>مدیریت محدوده‌ها</span>
            </Link>
            <Link
              to="/datasets"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white hover:bg-stone-50 font-semibold rounded-lg"
            >
              <Upload className="w-3.5 h-3.5 text-forest-700" />
              <span>فایل‌های تکمیلی GIS</span>
            </Link>
            {areaId && (
              <Link
                to={`/map?areaId=${areaId}`}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg"
              >
                <MapIcon className="w-3.5 h-3.5" />
                <span>نمایش در نقشه پایش</span>
              </Link>
            )}
          </div>
        }
      />

      {/* Live Copernicus Connection Banner */}
      <ConnectionStatusBanner />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}
      {errorMsg && (
        <div className="p-3.5 bg-rose-50 border border-rose-200 text-rose-800 rounded-xl text-sm font-medium">
          {errorMsg}
        </div>
      )}

      {areas.length === 0 ? (
        <EmptyState
          description="هنوز محدوده جنگلی ثبت نشده است. ابتدا یک محدوده جنگلی تعریف کنید تا تصاویر ماهواره‌ای آن جست‌وجو شوند."
          action={
            <Link
              to="/map?drawAoi=1"
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-forest-800 text-white text-sm font-semibold rounded-lg"
            >
              ثبت محدوده جنگلی روی نقشه
            </Link>
          }
        />
      ) : (
        <>
          {/* Clean 5-Field Search Form */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              searchMutation.mutate();
            }}
            className="bg-white border border-stone-200 rounded-xl p-5 space-y-4 text-sm shadow-sm"
          >
            <h2 className="text-base font-bold text-stone-900 flex items-center gap-2 pb-2.5 border-b border-stone-200">
              <Search className="w-4 h-4 text-forest-700" />
              <span>جست‌وجوی تصاویر جدید ماهواره‌ای Sentinel-2</span>
            </h2>

            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3.5 text-xs">
              <div className="lg:col-span-2">
                <label className="block font-semibold text-stone-700 mb-1.5">محدوده جنگلی *</label>
                <select
                  value={areaId}
                  onChange={(e) => {
                    const val = e.target.value;
                    setAreaId(val);
                    setSelectedSceneIds([]);
                    setSearchParams(val ? { areaId: val } : {});
                    const found = areas.find((a) => String(a.id) === val);
                    if (found?.monitoring_start_date) {
                      setDateFrom(found.monitoring_start_date);
                    }
                  }}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white"
                >
                  {areas.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name} ({a.area_ha.toLocaleString('fa-IR')} هکتار)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">از تاریخ</label>
                <input
                  type="date"
                  value={dateFrom}
                  onChange={(e) => setDateFrom(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg ltr-num"
                />
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">تا تاریخ</label>
                <input
                  type="date"
                  value={dateTo}
                  onChange={(e) => setDateTo(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg ltr-num"
                />
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">فصل</label>
                <select
                  value={seasonKey}
                  onChange={(e) => setSeasonKey(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white"
                >
                  {SEASON_PRESETS.map((sp) => (
                    <option key={sp.key} value={sp.key}>
                      {sp.label}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">حداکثر درصد پوشش ابر</label>
                <input
                  type="number"
                  min="0"
                  max="100"
                  value={maxCloudCover}
                  onChange={(e) => setMaxCloudCover(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg ltr-num"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
              <span className="text-xs text-stone-500">
                {activeArea
                  ? `برنامه پایش: ${activeArea.project_name || '—'} | تصاویر آماده فعلی: ${(
                      activeArea.processed_scenes_count || 0
                    ).toLocaleString('fa-IR')} مورد`
                  : ''}
              </span>
              <button
                type="submit"
                disabled={searchMutation.isPending || !canManageData}
                className="inline-flex items-center justify-center gap-2 px-5 py-2.5 bg-forest-800 hover:bg-forest-900 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
              >
                {searchMutation.isPending ? (
                  <>
                    <Loader2 className="w-4 h-4 animate-spin" />
                    <span>در حال جست‌وجو در کوپرنیکوس...</span>
                  </>
                ) : (
                  <>
                    <Search className="w-4 h-4" />
                    <span>جست‌وجوی تصاویر</span>
                  </>
                )}
              </button>
            </div>
          </form>

          {/* Active Running Jobs Banner (only shown while a job is actively running) */}
          {activeJobs.length > 0 && (
            <div className="bg-sky-50 border border-sky-200 rounded-xl p-4 space-y-2.5 text-xs">
              {activeJobs.map((job) => (
                <div key={job.id} className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-2">
                    <Loader2 className="w-4 h-4 text-sky-700 animate-spin" />
                    <span className="font-bold text-sky-950">{JOB_STATUS_LABELS[job.status] || job.status}:</span>
                    <span className="text-sky-900">{job.current_stage}</span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="ltr-num font-mono font-bold text-sky-900">{job.progress_percent}%</span>
                    {canManageData && (
                      <button
                        type="button"
                        onClick={() => cancelJobMutation.mutate(job.job_code)}
                        className="inline-flex items-center gap-1 px-2.5 py-1 text-rose-700 bg-white border border-rose-300 rounded-lg"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        <span>لغو</span>
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* Clean Scenes Table */}
          <div className="bg-white border border-stone-200 rounded-xl overflow-hidden text-sm shadow-sm">
            <div className="p-4 border-b border-stone-200 flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-bold text-stone-900">
                  تصاویر موجود محدوده ({scenes.length.toLocaleString('fa-IR')} تاریخ)
                </h3>
                <p className="text-xs text-stone-500 mt-0.5">
                  تاریخ‌های مورد نظر را انتخاب کنید و دکمه «دریافت و آماده‌سازی تصویر» را بزنید.
                </p>
              </div>

              {canManageData && scenes.length > 0 && (
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => {
                      const unprocessed = scenes
                        .filter((s) => s.download_status !== 'processed')
                        .slice(0, 6)
                        .map((s) => s.id);
                      setSelectedSceneIds(unprocessed.length > 0 ? unprocessed : [scenes[0].id]);
                    }}
                    className="px-3 py-2 border border-stone-300 bg-white rounded-lg hover:bg-stone-50 font-medium"
                  >
                    انتخاب تصاویر آماده دریافت
                  </button>
                  {scenes.filter((s) => s.download_status === 'processed').length >= 2 && (
                    <button
                      type="button"
                      disabled={autoDetectMutation.isPending}
                      onClick={() => autoDetectMutation.mutate()}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 border border-forest-600 bg-forest-50 hover:bg-forest-100 text-forest-900 font-semibold rounded-lg disabled:opacity-50"
                    >
                      {autoDetectMutation.isPending ? (
                        <Loader2 className="w-4 h-4 animate-spin" />
                      ) : (
                        <ScanSearch className="w-4 h-4 text-forest-800" />
                      )}
                      <span>شناسایی پهنه‌های مشکوک محدوده</span>
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={selectedSceneIds.length === 0 || processMutation.isPending}
                    onClick={() => processMutation.mutate()}
                    className="inline-flex items-center gap-1.5 px-4 py-2 bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg disabled:opacity-50"
                  >
                    <DownloadCloud className="w-4 h-4" />
                    <span>
                      دریافت و آماده‌سازی تصویر ({selectedSceneIds.length.toLocaleString('fa-IR')})
                    </span>
                  </button>
                </div>
              )}
            </div>

            {scenesQuery.isLoading ? (
              <div className="p-8 text-center text-stone-500">در حال بارگذاری فهرست تصاویر...</div>
            ) : scenes.length === 0 ? (
              <div className="p-6">
                <EmptyState description="برای مشاهده تصاویر موجود، دکمه «جست‌وجوی تصاویر» را در فرم بالا بزنید." />
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-right">
                  <thead className="bg-stone-50 text-stone-600 border-b border-stone-200 text-xs">
                    <tr>
                      <th className="px-4 py-3 w-10">انتخاب</th>
                      <th className="px-4 py-3 font-semibold">تاریخ تصویربرداری</th>
                      <th className="px-4 py-3 font-semibold">درصد پوشش ابر</th>
                      <th className="px-4 py-3 font-semibold">پوشش محدوده جنگلی</th>
                      <th className="px-4 py-3 font-semibold">وضعیت تصویر</th>
                      <th className="px-4 py-3 font-semibold">نمایش</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-stone-100 text-sm">
                    {scenes.map((sc) => {
                      const checked = selectedSceneIds.includes(sc.id);
                      const isProc = sc.download_status === 'processed';
                      return (
                        <tr
                          key={sc.id}
                          className={`transition-colors ${checked ? 'bg-forest-50/70' : 'hover:bg-stone-50'}`}
                        >
                          <td className="px-4 py-3">
                            <input
                              type="checkbox"
                              checked={checked}
                              onChange={() => toggleScene(sc.id)}
                              className="accent-forest-700 w-4 h-4"
                            />
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap">
                            <div className="font-bold text-stone-900">{formatJalaliDate(sc.acquisition_date)}</div>
                            <div className="text-xs text-stone-500 ltr-num font-mono">
                              {sc.acquisition_date.slice(0, 10)}
                            </div>
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap">
                            <span
                              className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-md border text-xs ltr-num font-mono ${
                                sc.cloud_cover <= 10
                                  ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                                  : sc.cloud_cover <= 30
                                  ? 'bg-amber-50 text-amber-900 border-amber-200'
                                  : 'bg-stone-100 text-stone-700 border-stone-300'
                              }`}
                            >
                              <Cloud className="w-3.5 h-3.5" />
                              {sc.cloud_cover.toFixed(1)}%
                            </span>
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap ltr-num font-mono text-xs font-semibold text-stone-800">
                            {sc.aoi_coverage_percent.toFixed(0)}%
                          </td>
                          <td className="px-4 py-3">
                            <div className="flex items-center gap-1.5 text-xs">
                              {isProc && <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0" />}
                              <span className={`font-semibold ${isProc ? 'text-emerald-800' : 'text-stone-700'}`}>
                                {SCENE_DOWNLOAD_STATUS_LABELS[sc.download_status] || sc.download_status}
                              </span>
                            </div>
                          </td>
                          <td className="px-4 py-3 whitespace-nowrap">
                            {isProc ? (
                              <Link
                                to={`/map?areaId=${sc.area_id}&sceneId=${sc.id}`}
                                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-forest-50 text-forest-900 border border-forest-200 hover:bg-forest-100 text-xs font-semibold"
                              >
                                <MapIcon className="w-3.5 h-3.5" />
                                <span>مشاهده در نقشه</span>
                              </Link>
                            ) : (
                              <span className="text-xs text-stone-400">نیازمند دریافت</span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Progressive Disclosure: Advanced Search/Processing Settings, Product IDs, and Job History */}
          <DetailsDisclosure title="جزئیات بیشتر (تنظیمات پیشرفته، شناسه محصولات و تاریخچه پردازش)">
            <div className="space-y-5 text-xs">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3.5">
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">حداقل پوشش محدوده (٪)</label>
                  <input
                    type="number"
                    min="5"
                    max="100"
                    value={minAoiCoverage}
                    onChange={(e) => setMinAoiCoverage(e.target.value)}
                    className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg ltr-num"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">جست‌وجوی شناسه محصول (اختیاری)</label>
                  <input
                    value={productIdQuery}
                    onChange={(e) => setProductIdQuery(e.target.value)}
                    placeholder="S2A_MSIL2A_..."
                    className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg ltr-num font-mono"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">نحوه انتخاب تاریخ‌ها</label>
                  <select
                    value={samplingMode}
                    onChange={(e) => setSamplingMode(e.target.value as 'multi_year_balanced' | 'latest')}
                    className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white"
                  >
                    <option value="multi_year_balanced">توزیع متوازن بین سال‌ها</option>
                    <option value="latest">فقط جدیدترین تصاویر</option>
                  </select>
                </div>
                <div>
                  <label className="block font-semibold text-stone-700 mb-1">حداکثر تعداد نتایج</label>
                  <input
                    type="number"
                    min="4"
                    max="150"
                    value={limit}
                    onChange={(e) => setLimit(e.target.value)}
                    className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg ltr-num"
                  />
                </div>
              </div>

              {canManageData && (
                <div className="pt-3 border-t border-stone-100 flex flex-wrap items-center gap-4">
                  <span className="font-semibold text-stone-700">شاخص‌های تولیدی هنگام دریافت تصویر:</span>
                  {(['RGB', 'FALSE_COLOR', 'NDVI', 'NDMI', 'NDRE'] as const).map((p) => (
                    <label key={p} className="inline-flex items-center gap-1.5 cursor-pointer">
                      <input
                        type="checkbox"
                        checked={selectedIndices.includes(p)}
                        onChange={() => toggleIndexOption(p)}
                        className="accent-forest-700"
                      />
                      <span className="ltr-num font-mono">{p}</span>
                    </label>
                  ))}
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={cloudMaskEnabled}
                      onChange={(e) => setCloudMaskEnabled(e.target.checked)}
                      className="accent-forest-700"
                    />
                    <span>حذف خودکار ابر و سایه</span>
                  </label>
                  <label className="inline-flex items-center gap-1.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={forceReprocess}
                      onChange={(e) => setForceReprocess(e.target.checked)}
                      className="accent-forest-700"
                    />
                    <span>اصلاح و پردازش مجدد</span>
                  </label>
                </div>
              )}

              {scenes.length > 0 && (
                <div className="pt-3 border-t border-stone-100">
                  <div className="font-bold text-stone-800 mb-2">شناسه‌های رسمی تصاویر Sentinel-2 ثبت‌شده:</div>
                  <div className="max-h-40 overflow-y-auto divide-y divide-stone-100 border border-stone-200 rounded-lg px-3">
                    {scenes.map((sc) => (
                      <div key={sc.id} className="py-1.5 flex flex-wrap items-center justify-between gap-2">
                        <span className="ltr-num font-mono text-[11px] text-stone-800">{sc.product_id}</span>
                        <span className="text-stone-500 ltr-num font-mono text-[11px]">
                          {sc.mgrs_tile || '—'} | {sc.crs_epsg || 'UTM'}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {jobs.length > 0 && (
                <div className="pt-3 border-t border-stone-100 space-y-2">
                  <div className="font-bold text-stone-800">تاریخچه پردازش‌های واقعی تصاویر ({jobs.length.toLocaleString('fa-IR')})</div>
                  <div className="divide-y divide-stone-100 border border-stone-200 rounded-lg px-3 max-h-48 overflow-y-auto">
                    {jobs.map((job) => (
                      <div key={job.id} className="py-2 flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <span className="font-semibold text-stone-800">
                            {JOB_STATUS_LABELS[job.status] || job.status}
                          </span>
                          <span className="text-stone-500 mr-2">
                            ({job.scene_ids_json.length.toLocaleString('fa-IR')} تصویر)
                          </span>
                          {job.error_message && <span className="text-rose-700 mr-2">— {job.error_message}</span>}
                        </div>
                        <span className="text-stone-500">{formatJalaliDateTime(job.created_at)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </DetailsDisclosure>
        </>
      )}
    </div>
  );
};
