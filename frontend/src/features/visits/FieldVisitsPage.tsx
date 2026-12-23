import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router-dom';
import { GeoJSON, MapContainer, Marker } from 'react-leaflet';
import { AlertOctagon, ClipboardCheck, Download, Paperclip } from 'lucide-react';
import { apiDownloadBlob, apiRequest } from '../../services/apiClient';
import type { AnomalyDetail, FieldVisit, PaginatedAnomalies } from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  DetailsDisclosure,
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  SuccessBanner,
} from '../../components/ui/StateViews';
import {
  BaseTileLayer,
  createPlotDivIcon,
  DEFAULT_ZAGROS_CENTER,
  extractGeometryBounds,
  FitToGeometries,
  MapClickPicker,
} from '../../components/map/LeafletHelpers';
import {
  CANOPY_CONDITION_LABELS,
  formatJalaliDate,
  SEVERITY_LABELS,
  VISIT_RESULT_LABELS,
} from '../../utils/labels';

export const FieldVisitsPage: React.FC = () => {
  const { user, canReviewAnomalies } = useAuth();
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const preselectedAnomalyId = searchParams.get('anomalyId') || '';

  const [anomalyId, setAnomalyId] = useState(preselectedAnomalyId);
  const [visitDate, setVisitDate] = useState(new Date().toISOString().slice(0, 10));
  const [observerName, setObserverName] = useState(user?.full_name || '');
  const [result, setResult] = useState('drought_stress_observed');
  const [canopyCondition, setCanopyCondition] = useState('moderate_dieback');
  const [severity, setSeverity] = useState('moderate');
  const [notes, setNotes] = useState('');
  const [lon, setLon] = useState('');
  const [lat, setLat] = useState('');
  const [attachmentFile, setAttachmentFile] = useState<File | null>(null);
  const [attachmentCaption, setAttachmentCaption] = useState('');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const anomaliesQuery = useQuery({
    queryKey: ['anomalies-for-visit-select'],
    queryFn: () => apiRequest<PaginatedAnomalies>('/anomalies?page=1&page_size=100'),
  });

  useEffect(() => {
    if (!anomalyId && anomaliesQuery.data?.items.length) {
      setAnomalyId(String(anomaliesQuery.data.items[0].id));
    }
  }, [anomalyId, anomaliesQuery.data]);

  const selectedAnomalyQuery = useQuery({
    queryKey: ['anomaly-detail-visit', anomalyId],
    queryFn: () => apiRequest<AnomalyDetail>(`/anomalies/${anomalyId}`),
    enabled: Boolean(anomalyId),
  });

  // Auto-derive real centroid from selected suspected area geometry (never hardcoded coordinates)
  useEffect(() => {
    const geom = selectedAnomalyQuery.data?.geom;
    if (!geom) return;
    const b = extractGeometryBounds(geom);
    if (b) {
      const c = b.getCenter();
      setLon(c.lng.toFixed(5));
      setLat(c.lat.toFixed(5));
    }
  }, [selectedAnomalyQuery.data]);

  const visitsQuery = useQuery({
    queryKey: ['visits-list'],
    queryFn: () => apiRequest<FieldVisit[]>('/visits'),
  });

  const submitVisitMutation = useMutation({
    mutationFn: async () => {
      if (!anomalyId) throw new Error('پهنه مشکوک مرتبط را انتخاب کنید.');
      if (!observerName.trim()) throw new Error('نام کارشناس بازدیدکننده را وارد کنید.');

      const parsedLon = lon.trim() ? Number(lon) : NaN;
      const parsedLat = lat.trim() ? Number(lat) : NaN;
      const geom =
        !Number.isNaN(parsedLon) && !Number.isNaN(parsedLat)
          ? { type: 'Point', coordinates: [parsedLon, parsedLat] }
          : undefined;

      const createdVisit = await apiRequest<FieldVisit>(`/anomalies/${anomalyId}/visits`, {
        method: 'POST',
        body: JSON.stringify({
          visit_date: visitDate,
          observer_name: observerName.trim(),
          result,
          canopy_condition: canopyCondition,
          severity: severity || undefined,
          notes: notes.trim() || undefined,
          geom,
          crs: 'EPSG:4326',
        }),
      });

      if (attachmentFile) {
        const form = new FormData();
        form.append('file', attachmentFile);
        if (attachmentCaption.trim()) {
          form.append('caption', attachmentCaption.trim());
        }
        await apiRequest(`/visits/${createdVisit.id}/attachments`, {
          method: 'POST',
          body: form,
        });
      }
      return createdVisit;
    },
    onSuccess: () => {
      setFeedback('نتیجه بازدید میدانی با موفقیت ثبت شد و وضعیت پهنه در گردش کار کارشناسی به‌روزرسانی گردید.');
      setFormError(null);
      setNotes('');
      setAttachmentFile(null);
      setAttachmentCaption('');
      void queryClient.invalidateQueries({ queryKey: ['visits-list'] });
      void queryClient.invalidateQueries({ queryKey: ['anomalies-paginated'] });
      void queryClient.invalidateQueries({ queryKey: ['anomaly-detail', anomalyId] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-summary'] });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : 'خطا در ثبت بازدید میدانی');
    },
  });

  const handleDownload = async (fileId: number) => {
    const { blob, filename } = await apiDownloadBlob(`/files/${fileId}/download`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (visitsQuery.isLoading) return <LoadingState message="در حال دریافت سوابق بازدیدهای میدانی..." />;
  if (visitsQuery.isError) {
    return (
      <ErrorState
        message={visitsQuery.error instanceof Error ? visitsQuery.error.message : 'خطا در دریافت بازدیدها'}
        onRetry={() => void visitsQuery.refetch()}
      />
    );
  }

  const visits = visitsQuery.data || [];
  const anomalyOptions = anomaliesQuery.data?.items || [];
  const markerLon = lon.trim() ? Number(lon) : NaN;
  const markerLat = lat.trim() ? Number(lat) : NaN;
  const activeAnomGeom = selectedAnomalyQuery.data?.geom || null;
  const activeParentAreaGeom = selectedAnomalyQuery.data?.area_geom || null;

  return (
    <div className="space-y-5">
      <PageHeader
        title="بازدیدهای میدانی"
        subtitle="ثبت و پیگیری مشاهدات زمینی کارشناسان در پهنه‌های مشکوک"
        actions={
          <Link
            to="/anomalies"
            className="inline-flex items-center gap-1.5 px-4 py-2 text-xs bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg"
          >
            <AlertOctagon className="w-4 h-4" />
            <span>فهرست پهنه‌های مشکوک</span>
          </Link>
        }
      />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}

      {/* Field Visit Form */}
      {canReviewAnomalies && anomalyOptions.length > 0 && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submitVisitMutation.mutate();
          }}
          className="bg-white border border-stone-200 rounded-xl p-5 space-y-4 text-sm shadow-sm"
        >
          <h2 className="text-base font-bold text-stone-900 pb-2.5 border-b border-stone-200 flex items-center gap-2">
            <ClipboardCheck className="w-4 h-4 text-forest-700" />
            <span>ثبت بازدید میدانی جدید</span>
          </h2>

          {formError && (
            <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg text-xs">{formError}</div>
          )}

          <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
            <div className="lg:col-span-2 grid grid-cols-1 sm:grid-cols-2 gap-3.5 text-xs">
              <div className="sm:col-span-2">
                <label className="block font-semibold text-stone-700 mb-1.5">پهنه مشکوک مورد بازدید *</label>
                <select
                  required
                  value={anomalyId}
                  onChange={(e) => setAnomalyId(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white"
                >
                  {anomalyOptions.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.location_title} — {a.area_name} ({a.area_ha.toLocaleString('fa-IR')} هکتار)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">تاریخ بازدید *</label>
                <input
                  required
                  type="date"
                  value={visitDate}
                  onChange={(e) => setVisitDate(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg ltr-num"
                />
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">نام کارشناس بازدیدکننده *</label>
                <input
                  required
                  value={observerName}
                  onChange={(e) => setObserverName(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg"
                />
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">نتیجه مشاهده میدانی *</label>
                <select
                  value={result}
                  onChange={(e) => setResult(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white"
                >
                  {Object.entries(VISIT_RESULT_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">وضعیت تاج درختان *</label>
                <select
                  value={canopyCondition}
                  onChange={(e) => setCanopyCondition(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white"
                >
                  {Object.entries(CANOPY_CONDITION_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">شدت آسیب مشاهده‌شده</label>
                <select
                  value={severity}
                  onChange={(e) => setSeverity(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg bg-white"
                >
                  {Object.entries(SEVERITY_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="block font-semibold text-stone-700 mb-1.5">تصویر یا فایل پیوست (اختیاری)</label>
                <input
                  type="file"
                  accept=".jpg,.jpeg,.png,.pdf"
                  onChange={(e) => setAttachmentFile(e.target.files?.[0] || null)}
                  className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-stone-50"
                />
              </div>

              <div className="sm:col-span-2">
                <label className="block font-semibold text-stone-700 mb-1.5">شرح مشاهدات کارشناس</label>
                <textarea
                  rows={2}
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                  className="w-full px-3 py-2 text-sm border border-stone-300 rounded-lg"
                  placeholder="وضعیت پایه‌های بلوط، علائم ظاهری، زادآوری یا عوامل محیطی مشاهده‌شده..."
                />
              </div>
            </div>

            {/* Map Location Picker */}
            <div className="flex flex-col text-xs space-y-2">
              <span className="font-semibold text-stone-700">محل دقیق بازدید روی نقشه (با کلیک قابل تغییر است):</span>
              <div className="flex-1 min-h-[230px] rounded-lg border border-stone-200 overflow-hidden">
                <MapContainer center={DEFAULT_ZAGROS_CENTER} zoom={15} className="h-full w-full">
                  <BaseTileLayer showScale />
                  {activeParentAreaGeom && (
                    <GeoJSON
                      key={`visit-area-${selectedAnomalyQuery.data?.area_id}`}
                      data={activeParentAreaGeom as never}
                      style={{ color: '#166534', weight: 2, dashArray: '6 4', fillColor: '#22c55e', fillOpacity: 0.06 }}
                    />
                  )}
                  {activeAnomGeom && (
                    <>
                      <FitToGeometries
                        geometries={[activeAnomGeom]}
                        focusGeometry={activeAnomGeom}
                        fitKey={`visit-anom-${anomalyId}`}
                        focusMaxZoom={16}
                      />
                      <GeoJSON
                        key={`visit-anom-${anomalyId}`}
                        data={activeAnomGeom as never}
                        style={{ color: '#be123c', weight: 2.5, fillColor: '#e11d48', fillOpacity: 0.3 }}
                      />
                    </>
                  )}
                  <MapClickPicker
                    onPickPoint={(pickedLon, pickedLat) => {
                      setLon(String(pickedLon));
                      setLat(String(pickedLat));
                    }}
                  />
                  {!Number.isNaN(markerLon) && !Number.isNaN(markerLat) && (
                    <Marker position={[markerLat, markerLon]} icon={createPlotDivIcon(true)} />
                  )}
                </MapContainer>
              </div>
            </div>
          </div>

          <DetailsDisclosure title="جزئیات بیشتر (مختصات جغرافیایی و عنوان پیوست)">
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
              <div>
                <label className="block font-semibold text-stone-700 mb-1">طول جغرافیایی (Lon)</label>
                <input
                  value={lon}
                  onChange={(e) => setLon(e.target.value)}
                  placeholder="انتخاب از نقشه"
                  className="w-full px-3 py-1.5 border border-stone-300 rounded-lg ltr-num"
                />
              </div>
              <div>
                <label className="block font-semibold text-stone-700 mb-1">عرض جغرافیایی (Lat)</label>
                <input
                  value={lat}
                  onChange={(e) => setLat(e.target.value)}
                  placeholder="انتخاب از نقشه"
                  className="w-full px-3 py-1.5 border border-stone-300 rounded-lg ltr-num"
                />
              </div>
              <div>
                <label className="block font-semibold text-stone-700 mb-1">توضیح فایل پیوست</label>
                <input
                  value={attachmentCaption}
                  onChange={(e) => setAttachmentCaption(e.target.value)}
                  placeholder="مثلاً: تصویر تاج درخت بلوط"
                  className="w-full px-3 py-1.5 border border-stone-300 rounded-lg"
                />
              </div>
            </div>
          </DetailsDisclosure>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={submitVisitMutation.isPending}
              className="px-5 py-2.5 bg-forest-800 hover:bg-forest-900 text-white text-sm font-semibold rounded-lg disabled:opacity-50"
            >
              {submitVisitMutation.isPending ? 'در حال ذخیره...' : 'ثبت بازدید میدانی'}
            </button>
          </div>
        </form>
      )}

      {/* Recorded Visits List */}
      <div className="bg-white border border-stone-200 rounded-xl overflow-hidden">
        <div className="px-5 py-3.5 border-b border-stone-200">
          <h2 className="text-base font-bold text-stone-900">
            سوابق بازدیدهای ثبت‌شده ({visits.length.toLocaleString('fa-IR')})
          </h2>
        </div>

        {visits.length === 0 ? (
          <div className="p-6">
            <EmptyState description="پس از ثبت مشاهدات میدانی کارشناسان، سوابق بازدید در این بخش نمایش داده می‌شود." />
          </div>
        ) : (
          <div className="divide-y divide-stone-100 text-sm">
            {visits.map((v) => (
              <div key={v.id} className="p-5 flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <Link
                      to={`/anomalies/${v.anomaly_id}`}
                      className="font-bold text-forest-800 hover:underline"
                    >
                      {v.location_title || `پهنه #${v.anomaly_id}`}
                    </Link>
                    <span className="text-xs text-stone-500">| تاریخ بازدید: {formatJalaliDate(v.visit_date)}</span>
                  </div>
                  <div className="font-semibold text-stone-800">
                    نتیجه: {VISIT_RESULT_LABELS[v.result] || v.result}
                  </div>
                  <div className="text-xs text-stone-600">
                    کارشناس: {v.observer_name} | وضعیت تاج:{' '}
                    {CANOPY_CONDITION_LABELS[v.canopy_condition] || v.canopy_condition} | شدت:{' '}
                    {v.severity ? SEVERITY_LABELS[v.severity] || v.severity : '—'}
                  </div>
                  {v.notes && <p className="text-xs text-stone-700 bg-stone-50 p-2.5 rounded-lg mt-1">{v.notes}</p>}
                </div>

                {v.attachments.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 shrink-0 text-xs">
                    {v.attachments.map((att) => (
                      <button
                        key={att.id}
                        type="button"
                        onClick={() => void handleDownload(att.file_id)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 bg-stone-50 hover:bg-stone-100 text-stone-800"
                      >
                        <Paperclip className="w-3.5 h-3.5" />
                        <span>{att.caption || att.data_file?.original_name || 'دریافت پیوست'}</span>
                        <Download className="w-3.5 h-3.5 mr-1" />
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
