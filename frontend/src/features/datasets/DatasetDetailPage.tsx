import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useParams } from 'react-router-dom';
import { GeoJSON, MapContainer } from 'react-leaflet';
import { AlertTriangle, ArrowRight, CheckCircle2, Download, RefreshCw } from 'lucide-react';
import { apiDownloadBlob, apiRequest } from '../../services/apiClient';
import type { DatasetDetail, GeoJSONGeometry } from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  DetailsDisclosure,
  ErrorState,
  LoadingState,
  PageHeader,
  QualityBadge,
  SuccessBanner,
  ValidationStatusBadge,
} from '../../components/ui/StateViews';
import { BaseTileLayer, DEFAULT_ZAGROS_CENTER, FitToGeometries } from '../../components/map/LeafletHelpers';
import { formatFileSize, formatJalaliDateTime } from '../../utils/labels';

export const DatasetDetailPage: React.FC = () => {
  const { id } = useParams<{ id: string }>();
  const { canManageData } = useAuth();
  const queryClient = useQueryClient();
  const [feedback, setFeedback] = useState<string | null>(null);

  const detailQuery = useQuery({
    queryKey: ['dataset-detail', id],
    queryFn: () => apiRequest<DatasetDetail>(`/datasets/${id}`),
    enabled: Boolean(id),
  });

  const revalidateMutation = useMutation({
    mutationFn: () => apiRequest(`/datasets/${id}/validate`, { method: 'POST' }),
    onSuccess: () => {
      setFeedback('بررسی مجدد فایل انجام شد.');
      void queryClient.invalidateQueries({ queryKey: ['dataset-detail', id] });
    },
  });

  const handleDownloadRaw = async (fileId: number) => {
    const { blob, filename } = await apiDownloadBlob(`/files/${fileId}/download`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (detailQuery.isLoading) return <LoadingState message="در حال بارگذاری مشخصات فایل..." />;
  if (detailQuery.isError || !detailQuery.data) {
    return (
      <ErrorState
        message={detailQuery.error instanceof Error ? detailQuery.error.message : 'فایل یافت نشد'}
        onRetry={() => void detailQuery.refetch()}
      />
    );
  }

  const ds = detailQuery.data;
  const bboxPoly: GeoJSONGeometry | null =
    ds.bbox_json && ds.bbox_json.length === 4
      ? {
          type: 'Polygon',
          coordinates: [
            [
              [ds.bbox_json[0], ds.bbox_json[1]],
              [ds.bbox_json[2], ds.bbox_json[1]],
              [ds.bbox_json[2], ds.bbox_json[3]],
              [ds.bbox_json[0], ds.bbox_json[3]],
              [ds.bbox_json[0], ds.bbox_json[1]],
            ],
          ],
        }
      : null;

  return (
    <div className="space-y-6">
      <PageHeader
        title={ds.name}
        subtitle={`منبع: ${ds.source}`}
        actions={
          <div className="flex items-center gap-2">
            {ds.file_id && (
              <button
                type="button"
                onClick={() => void handleDownloadRaw(ds.file_id!)}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white rounded-lg hover:bg-stone-50 font-semibold"
              >
                <Download className="w-4 h-4" />
                <span>دریافت فایل</span>
              </button>
            )}
            {canManageData && (
              <button
                type="button"
                disabled={revalidateMutation.isPending}
                onClick={() => revalidateMutation.mutate()}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs bg-forest-800 text-white rounded-lg hover:bg-forest-900 font-semibold"
              >
                <RefreshCw className={`w-4 h-4 ${revalidateMutation.isPending ? 'animate-spin' : ''}`} />
                <span>بررسی مجدد</span>
              </button>
            )}
            <Link
              to="/datasets"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white rounded-lg hover:bg-stone-50"
            >
              <ArrowRight className="w-4 h-4" />
              <span>بازگشت</span>
            </Link>
          </div>
        }
      />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
        <div className="lg:col-span-2 bg-white border border-stone-200 rounded-xl p-5 space-y-4 text-xs">
          <h2 className="text-base font-bold text-stone-900 pb-2 border-b border-stone-200">خلاصه مشخصات فایل</h2>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <div className="p-3 bg-stone-50 rounded-lg border border-stone-200">
              <span className="text-stone-500 block">وضعیت بررسی</span>
              <div className="mt-1.5">
                <ValidationStatusBadge status={ds.validation_status} />
              </div>
            </div>
            <div className="p-3 bg-stone-50 rounded-lg border border-stone-200">
              <span className="text-stone-500 block">کیفیت داده</span>
              <div className="mt-1.5">
                <QualityBadge level={ds.quality_level} />
              </div>
            </div>
            <div className="p-3 bg-stone-50 rounded-lg border border-stone-200">
              <span className="text-stone-500 block">تعداد عوارض / رکورد</span>
              <span className="text-base font-bold text-stone-900 mt-1 block">
                {ds.feature_count.toLocaleString('fa-IR')}
              </span>
            </div>
          </div>

          {ds.validation_errors_json.length === 0 ? (
            <div className="p-4 flex items-center gap-2 text-emerald-900 bg-emerald-50/60 border border-emerald-200 rounded-lg">
              <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
              <span>ساختار و مختصات این فایل بدون خطا تأیید شده است.</span>
            </div>
          ) : (
            <div className="divide-y divide-rose-100 bg-rose-50/40 border border-rose-200 rounded-lg">
              {ds.validation_errors_json.map((err, idx) => (
                <div key={idx} className="p-3 flex items-start gap-2.5">
                  <AlertTriangle className="w-4 h-4 text-rose-700 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-semibold text-rose-900">{err.item}: </span>
                    <span className="text-stone-800">{err.message}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="bg-white border border-stone-200 rounded-xl overflow-hidden flex flex-col">
          <div className="px-4 py-3 border-b border-stone-200 text-sm font-bold text-stone-800">محدوده مکانی فایل</div>
          <div className="h-60 w-full">
            {!bboxPoly ? (
              <div className="h-full flex items-center justify-center text-xs text-stone-500 p-4 text-center">
                محدوده مکانی ندارد
              </div>
            ) : (
              <MapContainer center={DEFAULT_ZAGROS_CENTER} zoom={11} className="h-full w-full">
                <BaseTileLayer />
                <FitToGeometries geometries={[bboxPoly]} />
                <GeoJSON
                  data={bboxPoly as never}
                  style={{ color: '#0369a1', weight: 2, fillColor: '#0ea5e9', fillOpacity: 0.18 }}
                />
              </MapContainer>
            )}
          </div>
        </div>
      </div>

      <DetailsDisclosure title="جزئیات بیشتر (فراداده فنی فایل)">
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
          <div>
            <span className="text-stone-500 block">شناسه فایل</span>
            <strong className="ltr-num font-mono">{ds.code}</strong>
          </div>
          <div>
            <span className="text-stone-500 block">سیستم مختصات</span>
            <strong className="ltr-num font-mono">{ds.crs || 'نامشخص'}</strong>
          </div>
          <div>
            <span className="text-stone-500 block">حجم فایل</span>
            <strong>{formatFileSize(ds.data_file?.size_bytes)}</strong>
          </div>
          <div>
            <span className="text-stone-500 block">زمان ثبت</span>
            <strong>{formatJalaliDateTime(ds.created_at)}</strong>
          </div>
        </div>
      </DetailsDisclosure>
    </div>
  );
};
