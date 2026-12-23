import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ChevronLeft, ChevronRight, Eye, Loader2, Map as MapIcon, ScanSearch, Search } from 'lucide-react';
import { apiRequest } from '../../services/apiClient';
import type { AnalysisRun, Area, PaginatedAnomalies } from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  PriorityBadge,
  SuccessBanner,
  WorkflowStatusBadge,
} from '../../components/ui/StateViews';
import {
  formatChangePercentOrDelta,
  formatJalaliDate,
  METRIC_CHANGE_TYPE_LABELS,
  WORKFLOW_STATUS_LABELS,
} from '../../utils/labels';

export const AnomaliesListPage: React.FC = () => {
  const { canManageData } = useAuth();
  const queryClient = useQueryClient();

  const [areaId, setAreaId] = useState('');
  const [status, setStatus] = useState('');
  const [search, setSearch] = useState('');
  const [sortBy, setSortBy] = useState('priority_score');
  const [page, setPage] = useState(1);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const areasQuery = useQuery({
    queryKey: ['all-areas'],
    queryFn: () => apiRequest<Area[]>('/projects/areas/all'),
  });

  const queryParams = useMemo(() => {
    const sp = new URLSearchParams();
    if (areaId) sp.set('area_id', areaId);
    if (status) sp.set('status', status);
    if (search.trim()) sp.set('search', search.trim());
    sp.set('sort_by', sortBy);
    sp.set('sort_order', sortBy === 'change_value' ? 'asc' : 'desc');
    sp.set('page', String(page));
    sp.set('page_size', '12');
    return sp.toString();
  }, [areaId, status, search, sortBy, page]);

  const anomaliesQuery = useQuery({
    queryKey: ['anomalies-paginated', queryParams],
    queryFn: () => apiRequest<PaginatedAnomalies>(`/anomalies?${queryParams}`),
  });

  const selectedAreaObj = useMemo(
    () => (areasQuery.data || []).find((a) => String(a.id) === areaId) || null,
    [areasQuery.data, areaId],
  );

  const autoDetectMutation = useMutation({
    mutationFn: async (targetAreaId: number) =>
      apiRequest<AnalysisRun>(`/analyses/areas/${targetAreaId}/auto-detect`, { method: 'POST' }),
    onSuccess: (run) => {
      const cnt = Number(run.summary_json?.detected_anomalies_count ?? 0);
      setErrorMsg(null);
      setFeedback(
        cnt > 0
          ? `شناسایی خودکار انجام شد و ${cnt.toLocaleString('fa-IR')} پهنه مشکوک از روی شاخص‌های Sentinel-2 استخراج گردید.`
          : 'تحلیل شاخص‌های ماهواره‌ای محدوده انجام شد و هیچ پهنه مشکوکی با افت معنادار پوشش گیاهی مشاهده نگردید.',
      );
      void queryClient.invalidateQueries({ queryKey: ['anomalies-paginated'] });
      void queryClient.invalidateQueries({ queryKey: ['map-layers'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] });
    },
    onError: (err) => {
      setErrorMsg(err instanceof Error ? err.message : 'خطا در اجرای شناسایی پهنه‌های مشکوک');
    },
  });

  if (anomaliesQuery.isLoading) return <LoadingState message="در حال دریافت فهرست پهنه‌های مشکوک..." />;
  if (anomaliesQuery.isError || !anomaliesQuery.data) {
    return (
      <ErrorState
        message={anomaliesQuery.error instanceof Error ? anomaliesQuery.error.message : 'خطا در دریافت فهرست پهنه‌های مشکوک'}
        onRetry={() => void anomaliesQuery.refetch()}
      />
    );
  }

  const paged = anomaliesQuery.data;

  return (
    <div className="space-y-5">
      <PageHeader
        title="پهنه‌های مشکوک"
        subtitle="فهرست پهنه‌های دارای تغییر غیرعادی پوشش گیاهی برای بررسی کارشناسی و اولویت‌بندی بازدید میدانی"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canManageData && selectedAreaObj && (selectedAreaObj.processed_scenes_count || 0) >= 2 && (
              <button
                type="button"
                disabled={autoDetectMutation.isPending}
                onClick={() => autoDetectMutation.mutate(selectedAreaObj.id)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-forest-600 bg-forest-50 hover:bg-forest-100 text-forest-900 font-semibold rounded-lg disabled:opacity-50"
              >
                {autoDetectMutation.isPending ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <ScanSearch className="w-3.5 h-3.5" />
                )}
                <span>شناسایی پهنه‌های این محدوده</span>
              </button>
            )}
            <Link
              to={areaId ? `/map?areaId=${areaId}` : '/map'}
              className="inline-flex items-center gap-1.5 px-4 py-2 text-xs bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg"
            >
              <MapIcon className="w-4 h-4" />
              <span>مشاهده پهنه‌ها روی نقشه</span>
            </Link>
          </div>
        }
      />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}
      {errorMsg && (
        <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-xl text-xs font-medium">
          {errorMsg}
        </div>
      )}

      {/* Simple Filter Bar */}
      <div className="bg-white border border-stone-200 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 text-sm shadow-sm">
        <div>
          <label className="block text-xs font-semibold text-stone-600 mb-1.5">محدوده جنگلی</label>
          <select
            value={areaId}
            onChange={(e) => {
              setAreaId(e.target.value);
              setPage(1);
            }}
            className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
          >
            <option value="">همه محدوده‌ها</option>
            {(areasQuery.data || []).map((a) => (
              <option key={a.id} value={a.id}>
                {a.name} ({a.area_ha.toLocaleString('fa-IR')} هکتار)
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-xs font-semibold text-stone-600 mb-1.5">جست‌وجوی محل یا محدوده</label>
          <div className="relative">
            <input
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
              className="w-full pl-3 pr-9 py-2 border border-stone-300 rounded-lg"
              placeholder="نام محدوده یا محل پهنه..."
            />
            <Search className="w-4 h-4 text-stone-400 absolute right-3 top-2.5" />
          </div>
        </div>

        <div>
          <label className="block text-xs font-semibold text-stone-600 mb-1.5">وضعیت بررسی کارشناس</label>
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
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
          <label className="block text-xs font-semibold text-stone-600 mb-1.5">ترتیب نمایش</label>
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value)}
            className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
          >
            <option value="priority_score">بالاترین اولویت بازدید</option>
            <option value="change_value">بیشترین میزان تغییر</option>
            <option value="area_ha">بیشترین مساحت پهنه</option>
            <option value="created_at">جدیدترین تاریخ شناسایی</option>
          </select>
        </div>
      </div>

      {/* Essential 6-Column Suspected Areas Table */}
      {paged.items.length === 0 ? (
        <EmptyState
          description={
            status || search.trim()
              ? 'پهنه‌ای با فیلتر انتخاب‌شده یافت نشد.'
              : selectedAreaObj && (selectedAreaObj.processed_scenes_count || 0) >= 2
              ? `برای محدوده «${selectedAreaObj.name}» تصاویر ماهواره‌ای آماده است؛ با زدن دکمه زیر، پهنه‌های مشکوک به تغییر پوشش گیاهی استخراج و روی نقشه رسم می‌شوند.`
              : 'برای شناسایی پهنه‌های مشکوک، ابتدا حداقل ۲ تاریخ تصویر ماهواره‌ای برای محدوده دریافت و پردازش کنید.'
          }
          action={
            canManageData && selectedAreaObj && (selectedAreaObj.processed_scenes_count || 0) >= 2 ? (
              <button
                type="button"
                disabled={autoDetectMutation.isPending}
                onClick={() => autoDetectMutation.mutate(selectedAreaObj.id)}
                className="inline-flex items-center gap-2 px-4 py-2 bg-forest-800 hover:bg-forest-900 text-white text-xs font-semibold rounded-lg disabled:opacity-50"
              >
                {autoDetectMutation.isPending ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <ScanSearch className="w-4 h-4" />
                )}
                <span>شناسایی خودکار پهنه‌های مشکوک از تصاویر</span>
              </button>
            ) : undefined
          }
        />
      ) : (
        <div className="bg-white border border-stone-200 rounded-xl overflow-hidden shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-right">
              <thead className="bg-stone-50 text-stone-600 border-b border-stone-200 text-xs">
                <tr>
                  <th className="px-4 py-3.5 font-semibold">محل پهنه</th>
                  <th className="px-4 py-3.5 font-semibold">تاریخ شناسایی</th>
                  <th className="px-4 py-3.5 font-semibold">نوع تغییر مشاهده‌شده</th>
                  <th className="px-4 py-3.5 font-semibold">میزان تغییر</th>
                  <th className="px-4 py-3.5 font-semibold">سطح اولویت بازدید</th>
                  <th className="px-4 py-3.5 font-semibold">وضعیت بررسی کارشناس</th>
                  <th className="px-4 py-3.5 font-semibold">اقدام</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {paged.items.map((item) => (
                  <tr key={item.id} className="hover:bg-stone-50/80 transition-colors">
                    <td className="px-4 py-3.5">
                      <div className="font-bold text-stone-900">{item.location_title}</div>
                      <div className="text-xs text-stone-500 mt-0.5">
                        {item.area_name} — {item.area_ha.toLocaleString('fa-IR')} هکتار
                      </div>
                    </td>
                    <td className="px-4 py-3.5 text-stone-700 whitespace-nowrap">
                      {formatJalaliDate(item.created_at)}
                    </td>
                    <td className="px-4 py-3.5 text-stone-800 font-medium">
                      {METRIC_CHANGE_TYPE_LABELS[item.metric] || item.metric}
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <span className="font-bold text-rose-800 ltr-num">
                        {formatChangePercentOrDelta(item.change_value, item.baseline_value)}
                      </span>
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <PriorityBadge score={item.priority_score} />
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <WorkflowStatusBadge status={item.status} />
                    </td>
                    <td className="px-4 py-3.5 whitespace-nowrap">
                      <Link
                        to={`/anomalies/${item.id}`}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-forest-50 hover:bg-forest-100 text-forest-900 border border-forest-200 text-xs font-semibold"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        <span>بررسی</span>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="px-5 py-3.5 border-t border-stone-200 flex items-center justify-between text-xs text-stone-600">
            <div>
              صفحه {paged.page.toLocaleString('fa-IR')} از {paged.total_pages.toLocaleString('fa-IR')} (مجموع:{' '}
              {paged.total.toLocaleString('fa-IR')} پهنه)
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={paged.page <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 disabled:opacity-40 bg-white hover:bg-stone-50 font-medium"
              >
                <ChevronRight className="w-3.5 h-3.5" />
                <span>قبلی</span>
              </button>
              <button
                type="button"
                disabled={paged.page >= paged.total_pages}
                onClick={() => setPage((p) => p + 1)}
                className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 disabled:opacity-40 bg-white hover:bg-stone-50 font-medium"
              >
                <span>بعدی</span>
                <ChevronLeft className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
