import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Link } from 'react-router-dom';
import { GeoJSON, MapContainer } from 'react-leaflet';
import { ArrowRight, Edit3, FolderPlus, LineChart, MapPin, Plus, RotateCcw, Satellite, Upload } from 'lucide-react';
import { apiRequest } from '../../services/apiClient';
import type { GeoJSONGeometry, Project, ProjectDetail } from '../../types/api';
import { useAuth } from '../auth/AuthContext';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  SuccessBanner,
} from '../../components/ui/StateViews';
import {
  BaseTileLayer,
  DEFAULT_ZAGROS_CENTER,
  FitToGeometries,
  PolygonDrawLayer,
} from '../../components/map/LeafletHelpers';

const projectSchema = z.object({
  name: z.string().min(2, 'نام برنامه پایش باید حداقل ۲ نویسه باشد'),
  code: z.string().optional(),
  region_name: z.string().optional(),
  description: z.string().optional(),
  status: z.enum(['active', 'draft', 'archived']),
});

type ProjectFormValues = z.infer<typeof projectSchema>;

export const ProjectsPage: React.FC = () => {
  const { canManageData } = useAuth();
  const queryClient = useQueryClient();

  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null);
  const [showProjectForm, setShowProjectForm] = useState(false);
  const [editingProject, setEditingProject] = useState<Project | null>(null);
  const [showAreaForm, setShowAreaForm] = useState(false);
  const [areaName, setAreaName] = useState('');
  const [areaDesc, setAreaDesc] = useState('');
  const [areaStartDate, setAreaStartDate] = useState('2018-01-01');
  const [areaGeoJsonText, setAreaGeoJsonText] = useState('');
  const [drawnVertices, setDrawnVertices] = useState<[number, number][]>([]);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const projectsQuery = useQuery({
    queryKey: ['projects-list'],
    queryFn: () => apiRequest<Project[]>('/projects'),
  });

  const activeProjectId = selectedProjectId ?? projectsQuery.data?.[0]?.id ?? null;

  const detailQuery = useQuery({
    queryKey: ['project-detail', activeProjectId],
    queryFn: () => apiRequest<ProjectDetail>(`/projects/${activeProjectId}`),
    enabled: activeProjectId !== null,
  });

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<ProjectFormValues>({
    resolver: zodResolver(projectSchema),
    defaultValues: { name: '', code: '', region_name: '', description: '', status: 'active' },
  });

  const saveProjectMutation = useMutation({
    mutationFn: async (vals: ProjectFormValues) => {
      if (editingProject) {
        return apiRequest<Project>(`/projects/${editingProject.id}`, {
          method: 'PATCH',
          body: JSON.stringify({
            name: vals.name,
            region_name: vals.region_name,
            description: vals.description,
            status: vals.status,
          }),
        });
      }
      return apiRequest<Project>('/projects', {
        method: 'POST',
        body: JSON.stringify({
          name: vals.name,
          code: vals.code || undefined,
          region_name: vals.region_name || undefined,
          description: vals.description || undefined,
          status: vals.status,
        }),
      });
    },
    onSuccess: (saved) => {
      setFeedback(editingProject ? 'مشخصات برنامه پایش ویرایش شد.' : 'برنامه پایش جدید ثبت شد.');
      setShowProjectForm(false);
      setEditingProject(null);
      setSelectedProjectId(saved.id);
      reset();
      void queryClient.invalidateQueries({ queryKey: ['projects-list'] });
      void queryClient.invalidateQueries({ queryKey: ['project-detail', saved.id] });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : 'خطا در ذخیره اطلاعات');
    },
  });

  const createAreaMutation = useMutation({
    mutationFn: async () => {
      if (!activeProjectId) throw new Error('برنامه پایشی انتخاب نشده است.');
      let parsedGeom: unknown;
      if (areaGeoJsonText.trim()) {
        try {
          parsedGeom = JSON.parse(areaGeoJsonText);
        } catch {
          throw new Error('فایل مرز محدوده ساختار معتبری ندارد.');
        }
      } else if (drawnVertices.length >= 3) {
        parsedGeom = {
          type: 'Polygon',
          coordinates: [[...drawnVertices, drawnVertices[0]]],
        };
      } else {
        throw new Error('حداقل ۳ نقطه روی نقشه مشخص کنید یا فایل مرز محدوده را بارگذاری نمایید.');
      }
      return apiRequest(`/projects/${activeProjectId}/areas`, {
        method: 'POST',
        body: JSON.stringify({
          name: areaName,
          description: areaDesc || undefined,
          monitoring_start_date: areaStartDate || '2018-01-01',
          geom: parsedGeom,
          crs: 'EPSG:4326',
          is_demo: false,
        }),
      });
    },
    onSuccess: () => {
      setFeedback('محدوده جنگلی جدید ثبت شد.');
      setShowAreaForm(false);
      setAreaName('');
      setAreaDesc('');
      setAreaGeoJsonText('');
      setDrawnVertices([]);
      void queryClient.invalidateQueries({ queryKey: ['project-detail', activeProjectId] });
      void queryClient.invalidateQueries({ queryKey: ['projects-list'] });
      void queryClient.invalidateQueries({ queryKey: ['all-areas'] });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : 'خطا در ثبت محدوده');
    },
  });

  if (projectsQuery.isLoading) return <LoadingState message="در حال بارگذاری محدوده‌های پایش..." />;
  if (projectsQuery.isError) {
    return (
      <ErrorState
        message={projectsQuery.error instanceof Error ? projectsQuery.error.message : 'خطا در دریافت اطلاعات'}
        onRetry={() => void projectsQuery.refetch()}
      />
    );
  }

  const projects = projectsQuery.data || [];
  const projectDetail = detailQuery.data;

  const openNewProject = () => {
    setEditingProject(null);
    setFormError(null);
    reset({ name: '', code: '', region_name: '', description: '', status: 'active' });
    setShowProjectForm(true);
  };

  const openEditProject = (p: Project) => {
    setEditingProject(p);
    setFormError(null);
    reset({
      name: p.name,
      code: p.code,
      region_name: p.region_name || '',
      description: p.description || '',
      status: p.status,
    });
    setShowProjectForm(true);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="مدیریت محدوده‌های جنگلی"
        subtitle="تعریف و ویرایش مرز محدوده‌های تحت پایش ماهواره‌ای"
        actions={
          <div className="flex items-center gap-2">
            {canManageData && (
              <button
                type="button"
                onClick={openNewProject}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-forest-800 hover:bg-forest-900 text-white text-xs font-semibold rounded-lg"
              >
                <FolderPlus className="w-4 h-4" />
                <span>برنامه پایش جدید</span>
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

      {showProjectForm && (
        <form
          onSubmit={handleSubmit((vals) => saveProjectMutation.mutate(vals))}
          className="bg-white border border-forest-300 rounded-xl p-5 space-y-4 text-xs"
        >
          <div className="flex items-center justify-between border-b border-stone-200 pb-2">
            <h3 className="text-sm font-bold text-forest-900">
              {editingProject ? `ویرایش: ${editingProject.name}` : 'تعریف برنامه پایش جدید'}
            </h3>
            <button
              type="button"
              onClick={() => setShowProjectForm(false)}
              className="text-stone-500 hover:text-stone-800"
            >
              انصراف
            </button>
          </div>
          {formError && <p className="text-rose-700 bg-rose-50 p-2.5 rounded-lg">{formError}</p>}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block font-semibold mb-1">عنوان برنامه پایش *</label>
              <input
                {...register('name')}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg"
                placeholder="پایش جنگل‌های بلوط کبیرکوه"
              />
              {errors.name && <p className="text-rose-700 mt-1">{errors.name.message}</p>}
            </div>
            <div>
              <label className="block font-semibold mb-1">استان / منطقه</label>
              <input
                {...register('region_name')}
                className="w-full px-3 py-2 border border-stone-300 rounded-lg"
                placeholder="استان ایلام"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">وضعیت</label>
              <select {...register('status')} className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white">
                <option value="active">فعال</option>
                <option value="draft">پیش‌نویس</option>
                <option value="archived">بایگانی‌شده</option>
              </select>
            </div>
          </div>
          <div>
            <label className="block font-semibold mb-1">توضیحات</label>
            <textarea
              {...register('description')}
              rows={2}
              className="w-full px-3 py-2 border border-stone-300 rounded-lg"
            />
          </div>
          <div className="flex justify-end">
            <button
              type="submit"
              disabled={saveProjectMutation.isPending}
              className="px-4 py-2 bg-forest-800 text-white font-semibold rounded-lg hover:bg-forest-900"
            >
              ذخیره
            </button>
          </div>
        </form>
      )}

      {projects.length === 0 ? (
        <EmptyState />
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5">
          <div className="space-y-3">
            {projects.map((p) => {
              const active = p.id === activeProjectId;
              return (
                <div
                  key={p.id}
                  onClick={() => setSelectedProjectId(p.id)}
                  className={`p-4 rounded-xl border cursor-pointer transition-colors ${
                    active ? 'bg-forest-50/70 border-forest-700' : 'bg-white border-stone-200 hover:border-stone-300'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <h3 className="text-sm font-bold text-stone-900">{p.name}</h3>
                    <span className="px-2 py-0.5 text-xs rounded-md bg-emerald-50 text-emerald-800 border border-emerald-200">
                      {p.status === 'active' ? 'فعال' : p.status === 'draft' ? 'پیش‌نویس' : 'بایگانی'}
                    </span>
                  </div>
                  {p.region_name && <p className="text-xs text-stone-600 mt-1">{p.region_name}</p>}
                  <div className="mt-3 flex items-center justify-between text-xs text-stone-600 pt-2 border-t border-stone-200/70">
                    <span>{p.areas_count.toLocaleString('fa-IR')} محدوده</span>
                    <span>{p.anomalies_count.toLocaleString('fa-IR')} پهنه مشکوک</span>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="lg:col-span-2">
            {detailQuery.isLoading || !projectDetail ? (
              <LoadingState message="در حال بارگذاری جزئیات محدوده..." />
            ) : (
              <div className="bg-white border border-stone-200 rounded-xl p-5 space-y-4">
                <div className="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-stone-200">
                  <div>
                    <h2 className="text-base font-bold text-stone-900">{projectDetail.name}</h2>
                    {projectDetail.description && (
                      <p className="text-xs text-stone-600 mt-1">{projectDetail.description}</p>
                    )}
                  </div>
                  {canManageData && (
                    <div className="flex items-center gap-2 text-xs">
                      <button
                        type="button"
                        onClick={() => openEditProject(projectDetail)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 border border-stone-300 rounded-lg hover:bg-stone-50"
                      >
                        <Edit3 className="w-3.5 h-3.5" />
                        <span>ویرایش</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setFormError(null);
                          setShowAreaForm(!showAreaForm);
                        }}
                        className="inline-flex items-center gap-1 px-3 py-1.5 bg-forest-800 text-white rounded-lg hover:bg-forest-900 font-semibold"
                      >
                        <Plus className="w-3.5 h-3.5" />
                        <span>افزودن محدوده جنگلی</span>
                      </button>
                    </div>
                  )}
                </div>

                {showAreaForm && (
                  <div className="p-4 bg-stone-50 border border-stone-200 rounded-xl space-y-3 text-xs">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h4 className="font-bold text-stone-800">ثبت محدوده جنگلی جدید</h4>
                      <div className="flex items-center gap-2">
                        <label className="inline-flex items-center gap-1 px-3 py-1.5 bg-white border border-stone-300 rounded-lg cursor-pointer hover:bg-stone-100 font-semibold">
                          <Upload className="w-3.5 h-3.5" />
                          <span>بارگذاری فایل GeoJSON</span>
                          <input
                            type="file"
                            accept=".geojson,.json"
                            onChange={async (e) => {
                              const f = e.target.files?.[0];
                              if (!f) return;
                              const txt = await f.text();
                              setAreaGeoJsonText(txt);
                              setDrawnVertices([]);
                              if (!areaName.trim()) {
                                setAreaName(f.name.replace(/\.(geojson|json)$/i, ''));
                              }
                            }}
                            className="hidden"
                          />
                        </label>
                        {drawnVertices.length > 0 && (
                          <button
                            type="button"
                            onClick={() => setDrawnVertices((prev) => prev.slice(0, -1))}
                            className="inline-flex items-center gap-1 px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white"
                          >
                            <RotateCcw className="w-3.5 h-3.5" />
                            <span>حذف آخرین نقطه</span>
                          </button>
                        )}
                      </div>
                    </div>
                    {formError && <p className="text-rose-700 bg-rose-50 p-2 rounded-lg">{formError}</p>}
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="block font-semibold mb-1">نام محدوده *</label>
                        <input
                          value={areaName}
                          onChange={(e) => setAreaName(e.target.value)}
                          className="w-full px-3 py-1.5 border border-stone-300 rounded-lg bg-white"
                        />
                      </div>
                      <div>
                        <label className="block font-semibold mb-1">تاریخ شروع پایش</label>
                        <input
                          type="date"
                          value={areaStartDate}
                          onChange={(e) => setAreaStartDate(e.target.value)}
                          className="w-full px-3 py-1.5 border border-stone-300 rounded-lg bg-white ltr-num"
                        />
                      </div>
                    </div>
                    <p className="text-stone-600">
                      گوشه‌های محدوده را روی نقشه پایین کلیک کنید (نقاط فعلی: {drawnVertices.length.toLocaleString('fa-IR')}).
                    </p>
                    <div className="flex justify-end gap-2">
                      <button
                        type="button"
                        onClick={() => {
                          setShowAreaForm(false);
                          setDrawnVertices([]);
                        }}
                        className="px-3 py-1.5 border border-stone-300 rounded-lg bg-white"
                      >
                        انصراف
                      </button>
                      <button
                        type="button"
                        disabled={!areaName.trim() || createAreaMutation.isPending}
                        onClick={() => createAreaMutation.mutate()}
                        className="px-4 py-1.5 bg-forest-800 text-white rounded-lg font-semibold disabled:opacity-50"
                      >
                        ذخیره محدوده
                      </button>
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <div className="space-y-2.5">
                    <h3 className="text-xs font-bold text-stone-700 flex items-center gap-1.5">
                      <MapPin className="w-4 h-4 text-forest-700" />
                      محدوده‌های ثبت‌شده ({projectDetail.areas.length.toLocaleString('fa-IR')})
                    </h3>
                    {projectDetail.areas.length === 0 ? (
                      <p className="text-xs text-stone-500">هنوز داده‌ای ثبت نشده است</p>
                    ) : (
                      projectDetail.areas.map((ar) => (
                        <div key={ar.id} className="p-3 rounded-lg border border-stone-200 bg-stone-50/70 text-xs space-y-2">
                          <div className="font-bold text-stone-900">{ar.name}</div>
                          <div className="text-stone-600 flex items-center justify-between">
                            <span>مساحت: {ar.area_ha.toLocaleString('fa-IR')} هکتار</span>
                            <span>تصاویر آماده: {(ar.processed_scenes_count || 0).toLocaleString('fa-IR')}</span>
                          </div>
                          <div className="pt-1.5 border-t border-stone-200 flex items-center gap-3">
                            <Link
                              to={`/satellite?areaId=${ar.id}`}
                              className="inline-flex items-center gap-1 text-forest-800 hover:underline font-semibold"
                            >
                              <Satellite className="w-3.5 h-3.5" />
                              <span>تصاویر ماهواره‌ای</span>
                            </Link>
                            <Link
                              to={`/timeline?areaId=${ar.id}`}
                              className="inline-flex items-center gap-1 text-sky-800 hover:underline font-semibold"
                            >
                              <LineChart className="w-3.5 h-3.5" />
                              <span>تحلیل زمانی</span>
                            </Link>
                          </div>
                        </div>
                      ))
                    )}
                  </div>

                  <div className="h-64 rounded-lg border border-stone-200 overflow-hidden">
                    <MapContainer center={DEFAULT_ZAGROS_CENTER} zoom={11} className="h-full w-full">
                      <BaseTileLayer />
                      {!showAreaForm && (
                        <FitToGeometries geometries={projectDetail.areas.map((a) => a.geom as GeoJSONGeometry)} />
                      )}
                      <PolygonDrawLayer
                        active={showAreaForm}
                        vertices={drawnVertices}
                        onAddVertex={(lon, lat) => {
                          setAreaGeoJsonText('');
                          setDrawnVertices((prev) => [...prev, [lon, lat]]);
                        }}
                      />
                      {projectDetail.areas.map((ar) => (
                        <GeoJSON
                          key={`proj-area-${ar.id}`}
                          data={ar.geom as never}
                          style={{ color: '#2d5337', weight: 2.5, fillColor: '#498257', fillOpacity: 0.2 }}
                        />
                      ))}
                    </MapContainer>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
