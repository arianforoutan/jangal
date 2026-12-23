import React, { useState } from 'react';
import { useForm } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Navigate, useNavigate } from 'react-router-dom';
import { AlertCircle, Eye, EyeOff, KeyRound, Trees } from 'lucide-react';
import { useAuth } from './AuthContext';
import { ApiClientError } from '../../services/apiClient';

const BIDI_AND_ZW_REGEX = /[\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g;
const PERSIAN_DIGITS = '۰۱۲۳۴۵۶۷۸۹';
const ARABIC_DIGITS = '٠١٢٣٤٥٦٧٨٩';

function normalizeCredential(raw: string): string {
  return raw
    .replace(BIDI_AND_ZW_REGEX, '')
    .replace(/[۰-۹]/g, (d) => String(PERSIAN_DIGITS.indexOf(d)))
    .replace(/[٠-٩]/g, (d) => String(ARABIC_DIGITS.indexOf(d)))
    .trim();
}

const MVP_QUICK_ACCOUNTS = [
  { label: 'مدیر سامانه', username: 'admin', password: 'Admin@Zagros1405' },
  { label: 'کارشناس پایش', username: 'expert', password: 'Expert@Zagros1405' },
  { label: 'کارشناس GIS', username: 'gis_manager', password: 'Data@Zagros1405' },
  { label: 'ناظر سازمانی', username: 'supervisor', password: 'Viewer@Zagros1405' },
] as const;

const loginSchema = z.object({
  username: z.string().min(3, 'نام کاربری را وارد کنید'),
  password: z.string().min(4, 'رمز عبور را وارد کنید'),
});

type LoginFormValues = z.infer<typeof loginSchema>;

export const LoginPage: React.FC = () => {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState<boolean>(false);

  const {
    register,
    handleSubmit,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { username: '', password: '' },
  });

  if (user) {
    return <Navigate to="/dashboard" replace />;
  }

  const onSubmit = async (values: LoginFormValues) => {
    setServerError(null);
    try {
      await login(normalizeCredential(values.username), normalizeCredential(values.password));
      navigate('/dashboard', { replace: true });
    } catch (err) {
      if (err instanceof ApiClientError) {
        setServerError(err.message);
      } else {
        setServerError('ارتباط با سرور برقرار نشد. لطفاً دوباره تلاش کنید.');
      }
    }
  };

  const handleQuickAccount = (username: string, password: string) => {
    setServerError(null);
    setValue('username', username, { shouldValidate: true });
    setValue('password', password, { shouldValidate: true });
  };

  return (
    <div className="min-h-screen bg-stone-100 flex flex-col justify-center items-center p-4" dir="rtl">
      <div className="w-full max-w-md bg-white border border-stone-200 rounded-xl shadow-sm overflow-hidden">
        <div className="bg-forest-900 text-white p-6 border-b border-forest-800">
          <div className="flex items-center gap-3.5">
            <div className="w-12 h-12 rounded-lg bg-forest-800 border border-forest-700 flex items-center justify-center shrink-0">
              <Trees className="w-6 h-6 text-forest-200" />
            </div>
            <div>
              <h1 className="text-lg font-bold leading-snug">سامانه پایش جنگل‌های بلوط زاگرس</h1>
              <p className="text-xs text-forest-200 mt-1">مؤسسه تحقیقات جنگل‌ها و مراتع کشور</p>
            </div>
          </div>
        </div>

        <form onSubmit={handleSubmit(onSubmit)} className="p-6 space-y-5" noValidate>
          {serverError && (
            <div className="flex items-start gap-2.5 p-3.5 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-sm">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{serverError}</span>
            </div>
          )}

          <div>
            <label htmlFor="username" className="block text-sm font-semibold text-stone-700 mb-1.5">
              نام کاربری
            </label>
            <input
              id="username"
              type="text"
              dir="ltr"
              autoComplete="username"
              {...register('username')}
              className="w-full px-3.5 py-2.5 text-sm border border-stone-300 rounded-lg focus:outline-none focus:border-forest-700 ltr-num text-left"
              placeholder="admin"
            />
            {errors.username && <p className="text-xs text-rose-700 mt-1.5">{errors.username.message}</p>}
          </div>

          <div>
            <label htmlFor="password" className="block text-sm font-semibold text-stone-700 mb-1.5">
              رمز عبور
            </label>
            <div className="relative">
              <input
                id="password"
                type={showPassword ? 'text' : 'password'}
                dir="ltr"
                autoComplete="current-password"
                {...register('password')}
                className="w-full pl-10 pr-3.5 py-2.5 text-sm border border-stone-300 rounded-lg focus:outline-none focus:border-forest-700 ltr-num text-left"
                placeholder="••••••••"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                className="absolute inset-y-0 left-0 px-3 flex items-center text-stone-500 hover:text-stone-700"
                aria-label={showPassword ? 'پنهان کردن رمز عبور' : 'نمایش رمز عبور'}
              >
                {showPassword ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
              </button>
            </div>
            {errors.password && <p className="text-xs text-rose-700 mt-1.5">{errors.password.message}</p>}
          </div>

          <button
            type="submit"
            disabled={isSubmitting}
            className="w-full py-2.5 px-4 bg-forest-800 hover:bg-forest-900 disabled:opacity-60 text-white text-sm font-semibold rounded-lg transition-colors flex items-center justify-center gap-2"
          >
            <KeyRound className="w-4 h-4" />
            <span>{isSubmitting ? 'در حال ورود...' : 'ورود به سامانه'}</span>
          </button>

          <div className="pt-3 border-t border-stone-200">
            <p className="text-xs text-stone-500 mb-2">پر کردن سریع اطلاعات ورود (ویژه ارائه MVP):</p>
            <div className="grid grid-cols-2 gap-2">
              {MVP_QUICK_ACCOUNTS.map((acc) => (
                <button
                  key={acc.username}
                  type="button"
                  onClick={() => handleQuickAccount(acc.username, acc.password)}
                  className="px-2.5 py-1.5 text-xs font-medium text-stone-700 bg-stone-50 hover:bg-forest-50 hover:text-forest-800 border border-stone-200 hover:border-forest-300 rounded-md transition-colors text-right flex items-center justify-between"
                >
                  <span>{acc.label}</span>
                  <span className="text-[11px] text-stone-400 font-mono" dir="ltr">
                    {acc.username}
                  </span>
                </button>
              ))}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
