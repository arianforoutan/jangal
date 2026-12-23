import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Play, RotateCw, XCircle } from 'lucide-react';
import { apiRequest } from '../../services/apiClient';
import type { AnalysisRun, Area, Project } from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  DetailsDisclosure,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  SuccessBanner,
} from '../../components/ui/StateViews';
import { formatJalaliDateTime, JOB_STATUS_LABELS } from '../../utils/labels';

export const AnalysesPage: React.FC = () => {
  const { canManageData } = useAuth();
  const queryClient = useQueryClient();

  const [projectId, setProjectId] = useState<string>('');
  const [areaId, setAreaId] = useState<string>('');
  const [baselineFrom, setBaselineFrom] = useState('2019-01-01');
  const [baselineTo, setBaselineTo] = useState('2021-12-31');
  const [compFrom, setCompFrom] = useState('2024-01-01');
  const [compTo, setCompTo] = useState(() => new Date().toISOString().slice(0, 10));
  const [ndviDropThreshold, setNdviDropThreshold] = useState('-0.06');
  const [ndmiDropThreshold, setNdmiDropThreshold] = useState('-0.06');
  const [minPatchHa, setMinPatchHa] = useState('0.12');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ['projects-list'],
    queryFn: () => apiRequest<Project[]>('/projects'),
  });

  useEffect(() => {
    if (!projectId && projectsQuery.data && projectsQuery.data.length > 0) {
      setProjectId(String(projectsQuery.data[0].id));
    }
  }, [projectId, projectsQuery.data]);

  const areasQuery = useQuery({
    queryKey: ['project-areas', projectId],
    queryFn: () => apiRequest<Area[]>(`/projects/${projectId}/areas`),
    enabled: Boolean(projectId),
  });

  useEffect(() => {
    if (areasQuery.data && areasQuery.data.length > 0) {
      const preferred =
        areasQuery.data.find((a) => (a.processed_scenes_count || 0) >= 2) || areasQuery.data[0];
      setAreaId(String(preferred.id));
    } else {
      setAreaId('');
    }
  }, [areasQuery.data]);

  const analysesQuery = useQuery({
    queryKey: ['analyses-list'],
    queryFn: () => apiRequest<AnalysisRun[]>('/analyses'),
    refetchInterval: (query) => {
      const list = query.state.data || [];
      return list.some((r) => ['queued', 'downloading', 'processing', 'running'].includes(r.status))
        ? 2000
        : false;
    },
  });

  const createSatelliteAnalysisMutation = useMutation({
    mutationFn: async () => {
      if (!projectId || !areaId) throw new Error('محدوده جنگلی را انتخاب کنید.');
      return apiRequest<AnalysisRun>('/analyses/satellite', {
        method: 'POST',
        body: JSON.stringify({
          project_id: Number(projectId),
          area_id: Number(areaId),
          indices: ['NDVI', 'NDMI', 'NDRE'],
          baseline_date_from: baselineFrom,
          baseline_date_to: baselineTo,
          comparison_date_from: compFrom,
          comparison_date_to: compTo,
          same_season_only: true,
          ndvi_drop_threshold: Number(ndviDropThreshold),
          ndmi_drop_threshold: Number(ndmiDropThreshold),
          ndre_drop_threshold: -0.05,
          min_patch_area_ha: Number(minPatchHa),
        }),
      });
    },
    onSuccess: () => {
      setFeedback('شناسایی تغییرات غیرعادی پوشش گیاهی با موفقیت ثبت شد.');
      setFormError(null);
      void queryClient.invalidateQueries({ queryKey: ['analyses-list'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] });
      void queryClient.invalidateQueries({ queryKey: ['map-layers'] });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : 'خطا در اجرای شناسایی تغییرات');
    },
  });

  const rerunMutation = useMutation({
    mutationFn: (runId: number) => apiRequest<AnalysisRun>(`/analyses/${runId}/rerun`, { method: 'POST' }),
    onSuccess: () => {
      setFeedback('تحلیل با موفقیت دوباره اجرا شد.');
      void queryClient.invalidateQueries({ queryKey: ['analyses-list'] });
    },
  });

  const cancelMutation = useMutation({
    mutationFn: (jobId: string) => apiRequest(`/jobs/${jobId}/cancel`, { method: 'POST' }),
    onSuccess: () => {
      setFeedback('پردازش لغو شد.');
      void queryClient.invalidateQueries({ queryKey: ['analyses-list'] });
    },
  });

  if (analysesQuery.isLoading) return <LoadingState message="در حال بارگذاری تاریخچه تحلیل‌ها..." />;
  if (analysesQuery.isError) {
    return (
      <ErrorState
        message={analysesQuery.error instanceof Error ? analysesQuery.error.message : 'خطا در دریافت تحلیل‌ها'}
        onRetry={() => void analysesQuery.refetch()}
      />
    );
  }

  const runs = analysesQuery.data || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="شناسایی تغییرات غیرعادی"
        subtitle="مقایسه تصاویر واقعی Sentinel-2 با دوره مبنای مقایسه و استخراج پهنه‌های مشکوک"
        actions={
          <Link
            to="/timeline"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white rounded-lg hover:bg-stone-50 font-medium"
          >
            <ArrowRight className="w-4 h-4" />
            <span>بازگشت به تحلیل زمانی</span>
          </Link>
        }
      />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}

      {canManageData && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createSatelliteAnalysisMutation.mutate();
          }}
          className="bg-white border border-stone-200 rounded-xl p-5 space-y-4 text-xs"
        >
          {formError && <div className="p-2.5 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg">{formError}</div>}

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
            <div>
              <label className="block font-semibold text-stone-700 mb-1">محدوده جنگلی *</label>
              <select
                value={areaId}
                onChange={(e) => setAreaId(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white text-sm"
              >
                {(areasQuery.data || []).map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block font-semibold text-stone-700 mb-1">شروع دوره مبنای مقایسه</label>
              <input
                type="date"
                required
                value={baselineFrom}
                onChange={(e) => setBaselineFrom(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg ltr-num text-sm"
              />
            </div>
            <div>
              <label className="block font-semibold text-stone-700 mb-1">پایان دوره مبنای مقایسه</label>
              <input
                type="date"
                required
                value={baselineTo}
                onChange={(e) => setBaselineTo(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg ltr-num text-sm"
              />
            </div>
            <div>
              <label className="block font-semibold text-stone-700 mb-1">شروع دوره بررسی جدید</label>
              <input
                type="date"
                required
                value={compFrom}
                onChange={(e) => setCompFrom(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg ltr-num text-sm"
              />
            </div>
            <div>
              <label className="block font-semibold text-stone-700 mb-1">پایان دوره بررسی جدید</label>
              <input
                type="date"
                required
                value={compTo}
                onChange={(e) => setCompTo(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg ltr-num text-sm"
              />
            </div>
          </div>

          <DetailsDisclosure title="جزئیات بیشتر (تنظیم آستانه‌های فنی)">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div>
                <label className="block font-semibold mb-1">حد کاهش سبزینگی (NDVI)</label>
                <input
                  type="number"
                  step="0.01"
                  max="-0.02"
                  min="-0.8"
                  value={ndviDropThreshold}
                  onChange={(e) => setNdviDropThreshold(e.target.value)}
                  className="w-full px-3 py-1.5 border border-stone-300 rounded-lg ltr-num"
                />
              </div>
              <div>
                <label className="block font-semibold mb-1">حد کاهش رطوبت (NDMI)</label>
                <input
                  type="number"
                  step="0.01"
                  max="-0.02"
                  min="-0.8"
                  value={ndmiDropThreshold}
                  onChange={(e) => setNdmiDropThreshold(e.target.value)}
                  className="w-full px-3 py-1.5 border border-stone-300 rounded-lg ltr-num"
                />
              </div>
              <div>
                <label className="block font-semibold mb-1">حداقل مساحت پهنه (هکتار)</label>
                <input
                  type="number"
                  step="0.05"
                  min="0.05"
                  max="20"
                  value={minPatchHa}
                  onChange={(e) => setMinPatchHa(e.target.value)}
                  className="w-full px-3 py-1.5 border border-stone-300 rounded-lg ltr-num"
                />
              </div>
            </div>
          </DetailsDisclosure>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={createSatelliteAnalysisMutation.isPending}
              className="inline-flex items-center gap-2 px-5 py-2.5 bg-forest-800 hover:bg-forest-900 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
            >
              <Play className="w-4 h-4" />
              <span>اجرای شناسایی تغییرات</span>
            </button>
          </div>
        </form>
      )}

      <div className="bg-white border border-stone-200 rounded-xl overflow-hidden">
        <div className="px-5 py-3.5 border-b border-stone-200">
          <h2 className="text-base font-bold text-stone-900">
            تاریخچه تحلیل‌های انجام‌شده ({runs.length.toLocaleString('fa-IR')})
          </h2>
        </div>

        {runs.length === 0 ? (
          <div className="p-6">
            <EmptyState />
          </div>
        ) : (
          <div className="divide-y divide-stone-100 text-sm">
            {runs.map((run) => {
              const detectedCount =
                typeof run.summary_json?.detected_anomalies_count === 'number'
                  ? run.summary_json.detected_anomalies_count
                  : null;
              const isActive = ['queued', 'downloading', 'processing', 'running'].includes(run.status);
              return (
                <div
                  key={run.id}
                  className="p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                >
                  <div className="space-y-1 text-xs">
                    <div className="font-bold text-sm text-stone-900">
                      مبنای مقایسه: <span className="ltr-num">{run.baseline_period}</span> ← دوره بررسی:{' '}
                      <span className="ltr-num">{run.comparison_period}</span>
                    </div>
                    <div className="text-stone-500">
                      وضعیت: <strong>{JOB_STATUS_LABELS[run.status] || run.status}</strong> | زمان ثبت:{' '}
                      {formatJalaliDateTime(run.created_at)}
                    </div>
                  </div>

                  <div className="flex items-center gap-2 text-xs shrink-0">
                    {detectedCount !== null && (
                      <Link
                        to={`/anomalies`}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-50 text-emerald-900 border border-emerald-200 font-semibold"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" />
                        <span>{detectedCount.toLocaleString('fa-IR')} پهنه شناسایی‌شده</span>
                      </Link>
                    )}
                    {isActive && canManageData && (
                      <button
                        type="button"
                        onClick={() => cancelMutation.mutate(run.job_id)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-rose-300 text-rose-700"
                      >
                        <XCircle className="w-3.5 h-3.5" />
                        <span>لغو</span>
                      </button>
                    )}
                    {!isActive && canManageData && (
                      <button
                        type="button"
                        onClick={() => rerunMutation.mutate(run.id)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 text-stone-700 hover:bg-stone-50"
                      >
                        <RotateCw className="w-3.5 h-3.5" />
                        <span>اجرای مجدد</span>
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
