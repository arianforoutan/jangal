import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Shield, UserPlus, Users } from 'lucide-react';
import { apiRequest } from '../../services/apiClient';
import type { AuditLogItem, User, UserRole } from '../../types/api';
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  SuccessBanner,
} from '../../components/ui/StateViews';
import { AUDIT_ACTION_LABELS, formatJalaliDateTime, ROLE_LABELS } from '../../utils/labels';

export const UsersAuditPage: React.FC = () => {
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<'users' | 'audit'>('users');
  const [showCreate, setShowCreate] = useState(false);

  const [username, setUsername] = useState('');
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [role, setRole] = useState<UserRole>('expert');
  const [feedback, setFeedback] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);

  const usersQuery = useQuery({
    queryKey: ['users-admin-list'],
    queryFn: () => apiRequest<User[]>('/users'),
  });

  const auditQuery = useQuery({
    queryKey: ['audit-logs-list'],
    queryFn: () => apiRequest<AuditLogItem[]>('/audit-logs?limit=150'),
    enabled: tab === 'audit',
  });

  const createUserMutation = useMutation({
    mutationFn: async () => {
      return apiRequest<User>('/users', {
        method: 'POST',
        body: JSON.stringify({
          username: username.trim(),
          full_name: fullName.trim(),
          email: email.trim() || undefined,
          password,
          role,
          is_active: true,
        }),
      });
    },
    onSuccess: (created) => {
      setFeedback(`حساب کاربری «${created.full_name}» با نقش «${ROLE_LABELS[created.role]}» ایجاد شد.`);
      setShowCreate(false);
      setUsername('');
      setFullName('');
      setEmail('');
      setPassword('');
      setFormError(null);
      void queryClient.invalidateQueries({ queryKey: ['users-admin-list'] });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : 'خطا در ایجاد کاربر');
    },
  });

  const updateUserMutation = useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: Partial<{ role: UserRole; is_active: boolean }> }) =>
      apiRequest<User>(`/users/${id}`, {
        method: 'PATCH',
        body: JSON.stringify(patch),
      }),
    onSuccess: () => {
      setFeedback('تغییرات دسترسی کاربر ذخیره شد.');
      void queryClient.invalidateQueries({ queryKey: ['users-admin-list'] });
    },
    onError: (err) => {
      setFormError(err instanceof Error ? err.message : 'خطا در به‌روزرسانی کاربر');
    },
  });

  if (usersQuery.isLoading) return <LoadingState message="در حال بارگذاری کاربران..." />;
  if (usersQuery.isError) {
    return (
      <ErrorState
        message={usersQuery.error instanceof Error ? usersQuery.error.message : 'خطا در دریافت فهرست کاربران'}
        onRetry={() => void usersQuery.refetch()}
      />
    );
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="کاربران و تنظیمات"
        subtitle="مدیریت حساب‌های کاربری، نقش‌های سازمانی و گزارش فعالیت‌های سامانه"
        actions={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setTab('users')}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold rounded-lg border ${
                tab === 'users' ? 'bg-forest-800 text-white border-forest-800' : 'bg-white border-stone-300'
              }`}
            >
              <Users className="w-3.5 h-3.5" />
              <span>کاربران سامانه</span>
            </button>
            <button
              type="button"
              onClick={() => setTab('audit')}
              className={`inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold rounded-lg border ${
                tab === 'audit' ? 'bg-forest-800 text-white border-forest-800' : 'bg-white border-stone-300'
              }`}
            >
              <Shield className="w-3.5 h-3.5" />
              <span>گزارش فعالیت‌ها</span>
            </button>
          </div>
        }
      />

      {feedback && <SuccessBanner message={feedback} onClose={() => setFeedback(null)} />}
      {formError && <div className="p-3 bg-rose-50 border border-rose-200 text-rose-800 rounded-lg text-xs">{formError}</div>}

      {tab === 'users' ? (
        <div className="space-y-4">
          <div className="flex justify-end">
            <button
              type="button"
              onClick={() => setShowCreate(!showCreate)}
              className="inline-flex items-center gap-1.5 px-4 py-2 bg-forest-800 hover:bg-forest-900 text-white text-xs font-semibold rounded-lg"
            >
              <UserPlus className="w-4 h-4" />
              <span>تعریف کاربر جدید</span>
            </button>
          </div>

          {showCreate && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                createUserMutation.mutate();
              }}
              className="bg-white border border-forest-300 rounded-xl p-5 space-y-4 text-xs"
            >
              <h3 className="text-sm font-bold text-forest-900 pb-2 border-b border-stone-200">
                تعریف حساب کاربری جدید
              </h3>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
                <div>
                  <label className="block font-semibold mb-1">نام کاربری (لاتین) *</label>
                  <input
                    required
                    minLength={3}
                    value={username}
                    onChange={(e) => setUsername(e.target.value)}
                    className="w-full px-3 py-2 border border-stone-300 rounded-lg ltr-num"
                    placeholder="expert_ilam"
                  />
                </div>
                <div>
                  <label className="block font-semibold mb-1">نام و عنوان سازمانی *</label>
                  <input
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    className="w-full px-3 py-2 border border-stone-300 rounded-lg"
                    placeholder="کارشناس پایش جنگل ایلام"
                  />
                </div>
                <div>
                  <label className="block font-semibold mb-1">پست الکترونیک</label>
                  <input
                    type="email"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    className="w-full px-3 py-2 border border-stone-300 rounded-lg ltr-num"
                  />
                </div>
                <div>
                  <label className="block font-semibold mb-1">رمز عبور (حداقل ۸ نویسه) *</label>
                  <input
                    required
                    type="password"
                    minLength={8}
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="w-full px-3 py-2 border border-stone-300 rounded-lg ltr-num"
                  />
                </div>
                <div>
                  <label className="block font-semibold mb-1">نقش سازمانی *</label>
                  <select
                    value={role}
                    onChange={(e) => setRole(e.target.value as UserRole)}
                    className="w-full px-3 py-2 border border-stone-300 rounded-lg bg-white"
                  >
                    <option value="admin">{ROLE_LABELS.admin}</option>
                    <option value="expert">{ROLE_LABELS.expert}</option>
                    <option value="data_manager">{ROLE_LABELS.data_manager}</option>
                    <option value="viewer">{ROLE_LABELS.viewer}</option>
                  </select>
                </div>
              </div>
              <div className="flex justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setShowCreate(false)}
                  className="px-3.5 py-2 border border-stone-300 rounded-lg"
                >
                  انصراف
                </button>
                <button
                  type="submit"
                  disabled={createUserMutation.isPending}
                  className="px-4 py-2 bg-forest-800 text-white font-semibold rounded-lg"
                >
                  ذخیره کاربر
                </button>
              </div>
            </form>
          )}

          <div className="bg-white border border-stone-200 rounded-xl overflow-hidden text-sm">
            <div className="overflow-x-auto">
              <table className="w-full text-right">
                <thead className="bg-stone-50 border-b border-stone-200 text-stone-600 text-xs">
                  <tr>
                    <th className="px-4 py-3">نام کاربری</th>
                    <th className="px-4 py-3">عنوان / نام</th>
                    <th className="px-4 py-3">نقش سازمانی</th>
                    <th className="px-4 py-3">وضعیت حساب</th>
                    <th className="px-4 py-3">آخرین ورود</th>
                    <th className="px-4 py-3">تغییر وضعیت</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-stone-100">
                  {(usersQuery.data || []).map((u) => (
                    <tr key={u.id}>
                      <td className="px-4 py-3 ltr-num font-mono font-bold text-stone-900">{u.username}</td>
                      <td className="px-4 py-3 font-medium">{u.full_name}</td>
                      <td className="px-4 py-3 text-xs">
                        <select
                          value={u.role}
                          onChange={(e) =>
                            updateUserMutation.mutate({
                              id: u.id,
                              patch: { role: e.target.value as UserRole },
                            })
                          }
                          className="px-2.5 py-1.5 border border-stone-300 rounded-lg bg-white"
                        >
                          <option value="admin">{ROLE_LABELS.admin}</option>
                          <option value="expert">{ROLE_LABELS.expert}</option>
                          <option value="data_manager">{ROLE_LABELS.data_manager}</option>
                          <option value="viewer">{ROLE_LABELS.viewer}</option>
                        </select>
                      </td>
                      <td className="px-4 py-3 text-xs">
                        <span
                          className={`px-2.5 py-1 rounded-md border font-semibold ${
                            u.is_active
                              ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                              : 'bg-rose-50 text-rose-800 border-rose-200'
                          }`}
                        >
                          {u.is_active ? 'فعال' : 'غیرفعال'}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-xs text-stone-500">{formatJalaliDateTime(u.last_login_at)}</td>
                      <td className="px-4 py-3 text-xs">
                        <button
                          type="button"
                          onClick={() =>
                            updateUserMutation.mutate({
                              id: u.id,
                              patch: { is_active: !u.is_active },
                            })
                          }
                          className="px-3 py-1.5 rounded-lg border border-stone-300 hover:bg-stone-100 text-stone-800"
                        >
                          {u.is_active ? 'غیرفعال‌سازی' : 'فعال‌سازی'}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : auditQuery.isLoading ? (
        <LoadingState message="در حال دریافت گزارش فعالیت‌ها..." />
      ) : (auditQuery.data || []).length === 0 ? (
        <EmptyState />
      ) : (
        <div className="bg-white border border-stone-200 rounded-xl overflow-hidden text-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-right">
              <thead className="bg-stone-50 border-b border-stone-200 text-stone-600 text-xs">
                <tr>
                  <th className="px-4 py-3">زمان</th>
                  <th className="px-4 py-3">کاربر</th>
                  <th className="px-4 py-3">شرح فعالیت</th>
                  <th className="px-4 py-3">نشانی شبکه</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-stone-100">
                {(auditQuery.data || []).map((lg) => (
                  <tr key={lg.id}>
                    <td className="px-4 py-3 text-xs text-stone-600 whitespace-nowrap">
                      {formatJalaliDateTime(lg.timestamp)}
                    </td>
                    <td className="px-4 py-3 ltr-num font-mono text-xs font-semibold">
                      {lg.actor_username || 'سامانه'}
                    </td>
                    <td className="px-4 py-3 font-medium text-stone-900">
                      {AUDIT_ACTION_LABELS[lg.action] || lg.action}
                    </td>
                    <td className="px-4 py-3 ltr-num font-mono text-xs text-stone-500">{lg.ip_address || '—'}</td>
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
