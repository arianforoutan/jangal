import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { ArrowRight, Eye, FileUp, Upload } from 'lucide-react';
import { apiRequest } from '../../services/apiClient';
import type { Dataset, Project } from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  SuccessBanner,
  ValidationStatusBadge,
} from '../../components/ui/StateViews';
import { formatFileSize, formatJalaliDateTime } from '../../utils/labels';

export const DatasetsPage: React.FC = () => {
  const { canManageData } = useAuth();
  const queryClient = useQueryClient();

  const [showUpload, setShowUpload] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState('');
  const [source, setSource] = useState('برداشت میدانی');
  const [projectId, setProjectId] = useState('');
  const [datasetType, setDatasetType] = useState('');
  const [description, setDescription] = useState('');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ['projects-list'],
    queryFn: () => apiRequest<Project[]>('/projects'),
  });

  const datasetsQuery = useQuery({
    queryKey: ['datasets-list'],
    queryFn: () => apiRequest<Dataset[]>('/datasets'),
  });

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!file) throw new Error('فایل مورد نظر را انتخاب کنید.');
      if (!name.trim()) throw new Error('عنوان فایل را وارد کنید.');

      const form = new FormData();
      form.append('file', file);
      form.append('name', name.trim());
      form.append('source', source.trim() || 'بارگذاری کارشناس');
      if (projectId) form.append('project_id', projectId);
      if (datasetType) form.append('dataset_type', datasetType);
      if (description.trim()) form.append('description', description.trim());

      return apiRequest<Dataset>('/datasets', {
        method: 'POST',
        body: form,
      });
    },
    onSuccess: (created) => {
      setFeedback(`فایل «${created.name}» بارگذاری و بررسی شد.`);
      setShowUpload(false);
      setFile(null);
      setName('');
      setDescription('');
      setUploadError(null);
      void queryClient.invalidateQueries({ queryKey: ['datasets-list'] });
    },
    onError: (err) => {
      setUploadError(err instanceof Error ? err.message : 'خطا در بارگذاری فایل');
    },
  });

  if (datasetsQuery.isLoading) return <LoadingState message="در حال بارگذاری فهرست فایل‌ها..." />;
  if (datasetsQuery.isError) {
    return (
      <ErrorState
        message={datasetsQuery.error instanceof Error ? datasetsQuery.error.message : 'خطا در دریافت اطلاعات'}
        onRetry={() => void datasetsQuery.refetch()}
      />
    );
  }

  const datasets = datasetsQuery.data || [];

  return (
    <div className="space-y-6">
      <PageHeader
        title="فایل‌های تکمیلی GIS"
        subtitle="بارگذاری و مدیریت قطعات نمونه زمینی و لایه‌های مکانی کمکی (GeoJSON، شیپ‌فایل، اکسل و GeoTIFF)"
        actions={
          <div className="flex items-center gap-2">
            {canManageData && (
              <button
                type="button"
                onClick={() => {
                  setUploadError(null);
                  setShowUpload(!showUpload);
                }}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-forest-800 hover:bg-forest-900 text-white text-xs font-semibold rounded-lg"
              >
                <Upload className="w-4 h-4" />
                <span>بارگذاری فایل جدید</span>
              </button>
            )}
            <Link
              to="/satellite"
              className="inline-flex items-center gap-1.5 px-3.5 py-2 text-xs border border-stone-300 bg-white rounded-lg hover:bg-stone-50 font-medium"
            >
              <ArrowRight className="w-4 h-4" />
              <span>بازگشت به داده‌ها و تصاویر</span>
            </Link>
          </div>
        }
      />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}

      {showUpload && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            uploadMutation.mutate();
          }}
          className="bg-white border border-forest-300 rounded-xl p-5 space-y-4 text-xs"
        >
          <div className="flex items-center justify-between border-b border-stone-200 pb-2">
            <h3 className="text-sm font-bold text-forest-900 flex items-center gap-1.5">
              <FileUp className="w-4 h-4" />
              بارگذاری فایل مکانی یا جدولی جدید
            </h3>
            <button type="button" onClick={() => setShowUpload(false)} className="text-stone-500 hover:text-stone-800">
              انصراف
            </button>
          </div>

          {uploadError && <div className="p-2.5 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg">{uploadError}</div>}

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3.5">
            <div>
              <label className="block font-semibold mb-1">عنوان فایل *</label>
              <input
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg"
                placeholder="قطعات نمونه برداشت میدانی"
              />
            </div>

            <div>
              <label className="block font-semibold mb-1">انتخاب فایل *</label>
              <input
                required
                type="file"
                accept=".geojson,.json,.csv,.xlsx,.tif,.tiff,.zip,.gpkg"
                onChange={(e) => setFile(e.target.files?.[0] || null)}
                className="w-full px-2.5 py-1.5 border border-stone-300 rounded-lg bg-stone-50"
              />
            </div>

            <div>
              <label className="block font-semibold mb-1">برنامه پایش مرتبط</label>
              <select
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
              >
                <option value="">عمومی</option>
                {(projectsQuery.data || []).map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block font-semibold mb-1">نوع داده</label>
              <select
                value={datasetType}
                onChange={(e) => setDatasetType(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
              >
                <option value="">تشخیص خودکار</option>
                <option value="field_samples">قطعات نمونه میدانی</option>
                <option value="vector">مرز یا لایه برداری</option>
                <option value="raster">تصویر رستری</option>
                <option value="tabular">جدول مشاهدات</option>
              </select>
            </div>

            <div>
              <label className="block font-semibold mb-1">منبع تهیه</label>
              <input
                value={source}
                onChange={(e) => setSource(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg"
              />
            </div>

            <div>
              <label className="block font-semibold mb-1">توضیحات</label>
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg"
              />
            </div>
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={uploadMutation.isPending}
              className="px-4 py-2 bg-forest-800 hover:bg-forest-900 text-white font-semibold rounded-lg disabled:opacity-50"
            >
              {uploadMutation.isPending ? 'در حال بررسی فایل...' : 'بارگذاری فایل'}
            </button>
          </div>
        </form>
      )}

      {datasets.length === 0 ? (
        <EmptyState />
      ) : (
        <div className="bg-white border border-stone-200 rounded-xl overflow-hidden text-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-right">
              <thead className="bg-stone-50 text-stone-600 border-b border-stone-200 text-xs">
                <tr>
                  <th className="px-4 py-3">عنوان فایل</th>
                  <th className="px-4 py-3">نوع و حجم</th>
                  <th className="px-4 py-3">تعداد رکورد</th>
                  <th className="px-4 py-3">وضعیت بررسی</th>
                  <th className="px-4 py-3">تاریخ ثبت</th>
                  <th className="px-4 py-3">جزئیات</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {datasets.map((ds) => (
                  <tr key={ds.id} className="hover:bg-stone-50">
                    <td className="px-4 py-3 font-bold text-stone-900">{ds.name}</td>
                    <td className="px-4 py-3 text-xs text-stone-600">
                      <span className="uppercase ltr-num font-mono font-semibold">{ds.file_format}</span> —{' '}
                      {formatFileSize(ds.data_file?.size_bytes)}
                    </td>
                    <td className="px-4 py-3">{ds.feature_count.toLocaleString('fa-IR')}</td>
                    <td className="px-4 py-3">
                      <ValidationStatusBadge status={ds.validation_status} />
                    </td>
                    <td className="px-4 py-3 text-xs text-stone-500">{formatJalaliDateTime(ds.created_at)}</td>
                    <td className="px-4 py-3">
                      <Link
                        to={`/datasets/${ds.id}`}
                        className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-stone-300 hover:bg-stone-100 text-xs font-semibold text-stone-800"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        <span>مشاهده</span>
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
