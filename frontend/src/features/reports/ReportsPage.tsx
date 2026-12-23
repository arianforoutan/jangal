import React, { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Download, FileSpreadsheet, Globe } from 'lucide-react';
import { apiDownloadBlob, apiRequest } from '../../services/apiClient';
import type { Project, ReportsOverview } from '../../types/api';
import {
  DecisionSupportNote,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  SuccessBanner,
} from '../../components/ui/StateViews';
import { CANOPY_CONDITION_LABELS, METRIC_CHANGE_TYPE_LABELS, VISIT_RESULT_LABELS } from '../../utils/labels';

type TabKey = 'anomalies' | 'field_visits' | 'review_status' | 'project_summary';

export const ReportsPage: React.FC = () => {
  const [projectId, setProjectId] = useState('');
  const [activeTab, setActiveTab] = useState<TabKey>('anomalies');
  const [exportBusy, setExportBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ['projects-list'],
    queryFn: () => apiRequest<Project[]>('/projects'),
  });

  const reportsQuery = useQuery({
    queryKey: ['reports-summary', projectId],
    queryFn: () =>
      apiRequest<ReportsOverview>(`/reports/summary${projectId ? `?project_id=${projectId}` : ''}`),
  });

  const triggerExport = async (format: 'xlsx' | 'csv' | 'geojson') => {
    setExportBusy(true);
    try {
      const { blob, filename } = await apiDownloadBlob('/reports/exports', {
        method: 'POST',
        body: JSON.stringify({
          report_type: activeTab,
          export_format: format,
          project_id: projectId ? Number(projectId) : null,
        }),
      });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      setFeedback(`فایل گزارش «${filename}» با موفقیت دریافت شد.`);
    } finally {
      setExportBusy(false);
    }
  };

  if (reportsQuery.isLoading) return <LoadingState message="در حال آماده‌سازی گزارش‌ها..." />;
  if (reportsQuery.isError || !reportsQuery.data) {
    return (
      <ErrorState
        message={reportsQuery.error instanceof Error ? reportsQuery.error.message : 'خطا در دریافت گزارش‌ها'}
        onRetry={() => void reportsQuery.refetch()}
      />
    );
  }

  const rep = reportsQuery.data;

  const tabs: { key: TabKey; label: string; count: number }[] = [
    { key: 'anomalies', label: 'پهنه‌های مشکوک', count: rep.anomalies_report.length },
    { key: 'field_visits', label: 'بازدیدهای میدانی', count: rep.field_visits_report.length },
    { key: 'review_status', label: 'خلاصه وضعیت بررسی', count: rep.review_status_report.length },
    { key: 'project_summary', label: 'خلاصه محدوده‌ها', count: rep.project_summary.length },
  ];

  return (
    <div className="space-y-5">
      <PageHeader
        title="گزارش‌ها"
        subtitle="دریافت خروجی و گزارش‌های واقعی پایش و بازدیدهای میدانی"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={exportBusy}
              onClick={() => void triggerExport('xlsx')}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-forest-800 hover:bg-forest-900 text-white text-xs font-semibold rounded-lg disabled:opacity-50"
            >
              <FileSpreadsheet className="w-4 h-4" />
              <span>دریافت فایل اکسل (.xlsx)</span>
            </button>
            <button
              type="button"
              disabled={exportBusy}
              onClick={() => void triggerExport('csv')}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-white border border-stone-300 hover:bg-stone-50 text-stone-800 text-xs font-semibold rounded-lg disabled:opacity-50"
            >
              <Download className="w-4 h-4" />
              <span>فایل CSV</span>
            </button>
            {activeTab === 'anomalies' && (
              <button
                type="button"
                disabled={exportBusy}
                onClick={() => void triggerExport('geojson')}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-white border border-stone-300 hover:bg-stone-50 text-stone-800 text-xs font-semibold rounded-lg disabled:opacity-50"
              >
                <Globe className="w-4 h-4" />
                <span>خروجی نقشه (GeoJSON)</span>
              </button>
            )}
          </div>
        }
      />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}

      {/* Report Tabs & Project Filter */}
      <div className="bg-white border border-stone-200 rounded-xl p-4 flex flex-wrap items-center justify-between gap-3 text-xs shadow-sm">
        <div className="flex flex-wrap gap-2">
          {tabs.map((t) => (
            <button
              key={t.key}
              type="button"
              onClick={() => setActiveTab(t.key)}
              className={`px-3.5 py-2 rounded-lg font-semibold border transition-colors ${
                activeTab === t.key
                  ? 'bg-forest-800 text-white border-forest-800'
                  : 'bg-stone-50 text-stone-700 border-stone-200 hover:bg-stone-100'
              }`}
            >
              {t.label} ({t.count.toLocaleString('fa-IR')})
            </button>
          ))}
        </div>

        {(projectsQuery.data || []).length > 1 && (
          <div className="flex items-center gap-2">
            <span className="font-semibold text-stone-600">برنامه پایش:</span>
            <select
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              className="px-3 py-1.5 border border-stone-300 rounded-lg bg-white"
            >
              <option value="">همه موارد</option>
              {(projectsQuery.data || []).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
        )}
      </div>

      {/* Report Table View */}
      <div className="bg-white border border-stone-200 rounded-xl overflow-hidden text-sm">
        {activeTab === 'project_summary' &&
          (rep.project_summary.length === 0 ? (
            <div className="p-6">
              <EmptyState />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-right">
                <thead className="bg-stone-50 border-b border-stone-200 text-stone-600 text-xs">
                  <tr>
                    <th className="px-4 py-3">عنوان برنامه پایش</th>
                    <th className="px-4 py-3">منطقه جغرافیایی</th>
                    <th className="px-4 py-3">تعداد محدوده</th>
                    <th className="px-4 py-3">مساحت کل (هکتار)</th>
                    <th className="px-4 py-3">پهنه‌های مشکوک</th>
                    <th className="px-4 py-3">بازدیدهای میدانی</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {rep.project_summary.map((r, i) => (
                    <tr key={i}>
                      <td className="px-4 py-3 font-bold text-stone-900">{String(r.project_name)}</td>
                      <td className="px-4 py-3 text-stone-700">{String(r.region_name)}</td>
                      <td className="px-4 py-3">{Number(r.areas_count).toLocaleString('fa-IR')}</td>
                      <td className="px-4 py-3">{Number(r.total_area_ha).toLocaleString('fa-IR')}</td>
                      <td className="px-4 py-3 font-bold text-rose-800">
                        {Number(r.anomalies_count).toLocaleString('fa-IR')}
                      </td>
                      <td className="px-4 py-3">{Number(r.field_visits_count).toLocaleString('fa-IR')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}

        {activeTab === 'anomalies' &&
          (rep.anomalies_report.length === 0 ? (
            <div className="p-6">
              <EmptyState />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-right">
                <thead className="bg-stone-50 border-b border-stone-200 text-stone-600 text-xs">
                  <tr>
                    <th className="px-4 py-3">محل پهنه</th>
                    <th className="px-4 py-3">مساحت (هکتار)</th>
                    <th className="px-4 py-3">نوع تغییر</th>
                    <th className="px-4 py-3">میزان تغییر</th>
                    <th className="px-4 py-3">سطح اولویت</th>
                    <th className="px-4 py-3">وضعیت بررسی کارشناس</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {rep.anomalies_report.map((r, i) => (
                    <tr key={i}>
                      <td className="px-4 py-3">
                        <div className="font-bold text-stone-900">{String(r.location_title)}</div>
                        <div className="text-xs text-stone-500">{String(r.area_name)}</div>
                      </td>
                      <td className="px-4 py-3">{Number(r.area_ha).toLocaleString('fa-IR')}</td>
                      <td className="px-4 py-3">
                        {METRIC_CHANGE_TYPE_LABELS[String(r.metric)] || String(r.metric)}
                      </td>
                      <td className="px-4 py-3 ltr-num font-mono font-bold text-rose-800">
                        {Number(r.change_value).toFixed(3)}
                      </td>
                      <td className="px-4 py-3">{String(r.priority_label)}</td>
                      <td className="px-4 py-3 font-semibold text-stone-800">{String(r.workflow_status)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}

        {activeTab === 'review_status' &&
          (rep.anomalies_report.length === 0 ? (
            <div className="p-6">
              <EmptyState />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-right">
                <thead className="bg-stone-50 border-b border-stone-200 text-stone-600 text-xs">
                  <tr>
                    <th className="px-4 py-3">وضعیت بررسی کارشناسی</th>
                    <th className="px-4 py-3">تعداد پهنه‌ها</th>
                    <th className="px-4 py-3">درصد</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {rep.review_status_report.map((r, i) => (
                    <tr key={i}>
                      <td className="px-4 py-3 font-bold text-stone-900">{String(r.status_label)}</td>
                      <td className="px-4 py-3 font-semibold">{Number(r.count).toLocaleString('fa-IR')}</td>
                      <td className="px-4 py-3">{Number(r.percentage).toLocaleString('fa-IR')}٪</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}

        {activeTab === 'field_visits' &&
          (rep.field_visits_report.length === 0 ? (
            <div className="p-6">
              <EmptyState />
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-right">
                <thead className="bg-stone-50 border-b border-stone-200 text-stone-600 text-xs">
                  <tr>
                    <th className="px-4 py-3">تاریخ بازدید</th>
                    <th className="px-4 py-3">محل پهنه</th>
                    <th className="px-4 py-3">کارشناس بازدیدکننده</th>
                    <th className="px-4 py-3">نتیجه مشاهده میدانی</th>
                    <th className="px-4 py-3">وضعیت تاج درختان</th>
                    <th className="px-4 py-3">توضیحات</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {rep.field_visits_report.map((r, i) => (
                    <tr key={i}>
                      <td className="px-4 py-3 ltr-num whitespace-nowrap">{String(r.visit_date)}</td>
                      <td className="px-4 py-3 font-bold text-stone-900">{String(r.location_title)}</td>
                      <td className="px-4 py-3">{String(r.observer_name)}</td>
                      <td className="px-4 py-3 font-semibold">
                        {VISIT_RESULT_LABELS[String(r.field_result)] || String(r.field_result)}
                      </td>
                      <td className="px-4 py-3">
                        {CANOPY_CONDITION_LABELS[String(r.canopy_condition)] || String(r.canopy_condition)}
                      </td>
                      <td className="px-4 py-3 text-xs text-stone-600">{String(r.notes || '—')}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
      </div>

      <DecisionSupportNote />
    </div>
  );
};
