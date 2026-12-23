import React, { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { GeoJSON, MapContainer } from 'react-leaflet';
import { ArrowLeft, RefreshCw, Wifi, WifiOff } from 'lucide-react';
import { apiRequest } from '../../services/apiClient';
import type { Area, DashboardSummary, ProviderStatus } from '../../types/api';
import {
  DecisionSupportNote,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
} from '../../components/ui/StateViews';
import { AUDIT_ACTION_LABELS, formatJalaliDateTime } from '../../utils/labels';
import { BaseTileLayer, DEFAULT_ZAGROS_CENTER, FitToGeometries } from '../../components/map/LeafletHelpers';

export const ConnectionStatusBanner: React.FC<{ compact?: boolean }> = ({ compact = false }) => {
  const queryClient = useQueryClient();
  const [rechecking, setRechecking] = useState(false);

  const providerQuery = useQuery({
    queryKey: ['satellite-provider-status'],
    queryFn: () => apiRequest<ProviderStatus>('/satellite/provider-status'),
    refetchInterval: (q) => (q.state.data?.connected ? 60000 : 10000),
  });

  const handleManualRecheck = async () => {
    setRechecking(true);
    try {
      const fresh = await apiRequest<ProviderStatus>('/satellite/provider-status?refresh=true');
      queryClient.setQueryData(['satellite-provider-status'], fresh);
    } catch {
      await providerQuery.refetch();
    } finally {
      setRechecking(false);
    }
  };

  if (providerQuery.isLoading) {
    return (
      <div className="px-4 py-3 bg-white border border-stone-200 rounded-xl text-sm text-stone-600">
        در حال بررسی اتصال به سرویس ماهواره‌ای کوپرنیکوس...
      </div>
    );
  }

  if (providerQuery.isError || !providerQuery.data) {
    return (
      <div className="flex flex-wrap items-center justify-between gap-2.5 px-4 py-3 bg-rose-50 border border-rose-200 rounded-xl text-sm text-rose-900">
        <div className="flex items-center gap-2.5">
          <WifiOff className="w-4 h-4 shrink-0" />
          <span>وضعیت اتصال به سرویس ماهواره‌ای قابل بررسی نیست.</span>
        </div>
        <button
          type="button"
          onClick={() => void handleManualRecheck()}
          disabled={rechecking}
          className="inline-flex items-center gap-1.5 px-3 py-1 text-xs font-semibold bg-white border border-rose-300 rounded-lg hover:bg-rose-100 disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${rechecking ? 'animate-spin' : ''}`} />
          <span>بررسی مجدد اتصال</span>
        </button>
      </div>
    );
  }

  const p = providerQuery.data;
  return (
    <div
      className={`flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-4 py-3 rounded-xl border text-sm ${
        p.connected ? 'bg-emerald-50/70 border-emerald-200 text-emerald-950' : 'bg-amber-50 border-amber-300 text-amber-950'
      }`}
    >
      <div className="flex flex-col gap-0.5">
        <div className="flex items-center gap-2.5">
          {p.connected ? (
            <Wifi className="w-4 h-4 text-emerald-700 shrink-0" />
          ) : (
            <WifiOff className="w-4 h-4 text-amber-700 shrink-0" />
          )}
          <span className="font-semibold">{p.connection_status_fa}</span>
          {p.connected && p.latency_ms != null && (
            <span className="text-xs text-emerald-800/80 ltr-num font-mono">({p.latency_ms} ms)</span>
          )}
        </div>
        {!compact && <span className="text-xs opacity-90 sm:pr-6">{p.notes_fa}</span>}
      </div>
      {!p.connected && (
        <button
          type="button"
          onClick={() => void handleManualRecheck()}
          disabled={rechecking}
          className="inline-flex items-center self-start sm:self-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-white border border-amber-400 text-amber-950 rounded-lg hover:bg-amber-100 disabled:opacity-50 shrink-0"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${rechecking ? 'animate-spin' : ''}`} />
          <span>بررسی مجدد اتصال</span>
        </button>
      )}
    </div>
  );
};

export const DashboardPage: React.FC = () => {
  const summaryQuery = useQuery({
    queryKey: ['dashboard-summary'],
    queryFn: () => apiRequest<DashboardSummary>('/dashboard/summary'),
  });

  const areasQuery = useQuery({
    queryKey: ['all-areas'],
    queryFn: () => apiRequest<Area[]>('/projects/areas/all'),
  });

  if (summaryQuery.isLoading || areasQuery.isLoading) return <LoadingState message="در حال دریافت وضعیت پایش..." />;
  if (summaryQuery.isError || !summaryQuery.data) {
    return (
      <ErrorState
        message={summaryQuery.error instanceof Error ? summaryQuery.error.message : 'خطا در دریافت اطلاعات داشبورد'}
        onRetry={() => void summaryQuery.refetch()}
      />
    );
  }

  const data = summaryQuery.data;
  const areas = areasQuery.data || [];
  const processedImages = areas.reduce((sum, a) => sum + (a.processed_scenes_count || 0), 0);

  const cards = [
    { label: 'محدوده‌های جنگلی تحت پایش', value: data.areas_count, link: '/satellite' },
    { label: 'تصاویر ماهواره‌ای پردازش‌شده', value: processedImages, link: '/satellite' },
    { label: 'پهنه‌های مشکوک در انتظار بررسی', value: data.pending_review_count, link: '/anomalies' },
    { label: 'بازدیدهای میدانی ثبت‌شده', value: data.field_visits_count, link: '/visits' },
  ];

  const allGeoms =
    data.summary_areas.length > 0
      ? data.summary_areas.map((a) => a.geom)
      : data.summary_anomalies.map((an) => an.geom);

  return (
    <div className="space-y-5">
      <PageHeader
        title="داشبورد"
        subtitle="خلاصه وضعیت پایش جنگل‌ها و آخرین فعالیت‌ها"
        actions={
          <Link
            to="/map"
            className="inline-flex items-center gap-1.5 px-4 py-2 bg-forest-800 hover:bg-forest-900 text-white text-xs font-semibold rounded-lg"
          >
            <span>مشاهده نقشه پایش</span>
            <ArrowLeft className="w-4 h-4" />
          </Link>
        }
      />

      <ConnectionStatusBanner compact />

      {data.areas_count === 0 ? (
        <EmptyState
          description="برای شروع پایش، ابتدا یک محدوده جنگلی در نقشه پایش ثبت کنید و تصاویر ماهواره‌ای آن را دریافت نمایید."
          action={
            <Link to="/map?drawAoi=1" className="px-4 py-2 bg-forest-800 text-white text-xs font-semibold rounded-lg">
              ثبت محدوده جنگلی
            </Link>
          }
        />
      ) : (
        <>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {cards.map((c) => (
              <Link
                key={c.label}
                to={c.link}
                className="bg-white border border-stone-200 hover:border-forest-600 rounded-xl p-5 transition-colors shadow-sm"
              >
                <div className="text-xs sm:text-sm text-stone-600">{c.label}</div>
                <div className="mt-2 text-2xl sm:text-3xl font-bold text-stone-900">
                  {c.value.toLocaleString('fa-IR')}
                </div>
              </Link>
            ))}
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-5 gap-5">
            <div className="lg:col-span-3 bg-white border border-stone-200 rounded-xl overflow-hidden shadow-sm">
              <div className="px-5 py-3.5 border-b border-stone-200 flex items-center justify-between">
                <h2 className="text-base font-bold text-stone-900">محدوده‌ها و پهنه‌های مشکوک</h2>
                <Link to="/map" className="text-xs font-semibold text-forest-800 hover:underline">
                  نقشه کامل پایش ←
                </Link>
              </div>
              <div className="h-80">
                <MapContainer center={DEFAULT_ZAGROS_CENTER} zoom={14} className="h-full w-full">
                  <BaseTileLayer showScale />
                  <FitToGeometries geometries={allGeoms} fitKey="dashboard-overview" maxZoom={15} />
                  {data.summary_areas.map((area) => (
                    <GeoJSON
                      key={`dash-area-${area.id}`}
                      data={area.geom as never}
                      style={{ color: '#166534', weight: 2.2, dashArray: '6 4', fillColor: '#22c55e', fillOpacity: 0.08 }}
                    />
                  ))}
                  {data.summary_anomalies.map((anom) => (
                    <GeoJSON
                      key={`dash-anom-${anom.id}`}
                      data={anom.geom as never}
                      style={{
                        color: anom.priority_score >= 0.7 ? '#be123c' : '#d97706',
                        weight: 1.5,
                        fillOpacity: 0.45,
                      }}
                    />
                  ))}
                </MapContainer>
              </div>
            </div>

            <div className="lg:col-span-2 bg-white border border-stone-200 rounded-xl overflow-hidden">
              <div className="px-5 py-3.5 border-b border-stone-200">
                <h2 className="text-base font-bold text-stone-900">آخرین فعالیت‌ها</h2>
              </div>
              {data.recent_activities.length === 0 ? (
                <div className="p-6 text-center text-sm text-stone-500">هنوز فعالیتی ثبت نشده است.</div>
              ) : (
                <ul className="divide-y divide-stone-100">
                  {data.recent_activities.slice(0, 7).map((act) => (
                    <li key={act.id} className="px-5 py-3 flex items-center justify-between gap-3 text-sm">
                      <span className="text-stone-800">{AUDIT_ACTION_LABELS[act.action] || act.action}</span>
                      <span className="text-xs text-stone-500 shrink-0">{formatJalaliDateTime(act.timestamp)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>
        </>
      )}

      <DecisionSupportNote />
    </div>
  );
};
