import React, { useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router-dom';
import {
  AlertOctagon,
  ClipboardCheck,
  FileSpreadsheet,
  LayoutDashboard,
  LineChart,
  LogOut,
  Map as MapIcon,
  Menu,
  Satellite,
  Settings,
  Trees,
  X,
} from 'lucide-react';
import { useAuth } from '../../features/auth/AuthContext';
import { ROLE_LABELS } from '../../utils/labels';

export const AppLayout: React.FC = () => {
  const { user, logout, isAdmin } = useAuth();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const location = useLocation();

  const navItems = [
    { to: '/dashboard', label: 'داشبورد', icon: LayoutDashboard, matchPrefixes: ['/dashboard'] },
    { to: '/map', label: 'نقشه پایش', icon: MapIcon, matchPrefixes: ['/map'] },
    { to: '/timeline', label: 'تحلیل زمانی', icon: LineChart, matchPrefixes: ['/timeline', '/analyses'] },
    { to: '/anomalies', label: 'پهنه‌های مشکوک', icon: AlertOctagon, matchPrefixes: ['/anomalies'] },
    { to: '/visits', label: 'بازدیدهای میدانی', icon: ClipboardCheck, matchPrefixes: ['/visits'] },
    {
      to: '/satellite',
      label: 'داده‌ها و تصاویر',
      icon: Satellite,
      matchPrefixes: ['/satellite', '/projects', '/datasets'],
    },
    { to: '/reports', label: 'گزارش‌ها', icon: FileSpreadsheet, matchPrefixes: ['/reports'] },
  ];

  const isNavItemActive = (prefixes: string[]) =>
    prefixes.some((p) => location.pathname === p || location.pathname.startsWith(`${p}/`));

  return (
    <div className="min-h-screen flex bg-stone-50 text-stone-800" dir="rtl">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex lg:flex-col lg:w-64 bg-forest-950 text-stone-100 border-l border-forest-900 shrink-0">
        <div className="p-5 border-b border-forest-900 flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-forest-800 border border-forest-700 flex items-center justify-center text-forest-200 shrink-0">
            <Trees className="w-5 h-5" />
          </div>
          <div>
            <div className="text-sm font-bold text-white leading-snug">سامانه پایش جنگل‌های زاگرس</div>
            <div className="text-xs text-forest-300 mt-0.5">مؤسسه تحقیقات جنگل‌ها و مراتع</div>
          </div>
        </div>

        <nav className="flex-1 p-3.5 space-y-1.5 overflow-y-auto" aria-label="منوی اصلی">
          {navItems.map((item) => {
            const Icon = item.icon;
            const active = isNavItemActive(item.matchPrefixes);
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={`flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                  active
                    ? 'bg-forest-800 text-white shadow-sm'
                    : 'text-stone-300 hover:bg-forest-900 hover:text-white'
                }`}
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          {isAdmin && (
            <div className="pt-3 mt-3 border-t border-forest-900">
              <div className="px-3.5 pb-1.5 text-[11px] font-semibold text-forest-400">مدیریت سامانه</div>
              <NavLink
                to="/users"
                className={({ isActive }) =>
                  `flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-forest-800 text-white shadow-sm'
                      : 'text-stone-300 hover:bg-forest-900 hover:text-white'
                  }`
                }
              >
                <Settings className="w-4 h-4 shrink-0" />
                <span>کاربران و تنظیمات</span>
              </NavLink>
            </div>
          )}
        </nav>

        <div className="p-4 border-t border-forest-900 bg-forest-950/90 text-xs space-y-3">
          <div>
            <div className="font-semibold text-white truncate">{user?.full_name}</div>
            <div className="text-forest-300 mt-0.5">{user ? ROLE_LABELS[user.role] || user.role : ''}</div>
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            className="w-full flex items-center justify-center gap-2 py-2 px-3 rounded-lg bg-forest-900 hover:bg-rose-900/80 text-stone-200 hover:text-white border border-forest-800 transition-colors font-medium"
          >
            <LogOut className="w-4 h-4" />
            <span>خروج از حساب</span>
          </button>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div className="fixed inset-0 bg-black/50" onClick={() => setMobileMenuOpen(false)} />
          <aside className="relative w-64 bg-forest-950 text-stone-100 flex flex-col z-10">
            <div className="p-4 border-b border-forest-900 flex items-center justify-between">
              <span className="text-sm font-bold">سامانه پایش جنگل‌های زاگرس</span>
              <button type="button" onClick={() => setMobileMenuOpen(false)} aria-label="بستن منو">
                <X className="w-5 h-5" />
              </button>
            </div>
            <nav className="flex-1 p-3 space-y-1.5 overflow-y-auto">
              {navItems.map((item) => {
                const Icon = item.icon;
                const active = isNavItemActive(item.matchPrefixes);
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    onClick={() => setMobileMenuOpen(false)}
                    className={`flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium ${
                      active ? 'bg-forest-800 text-white' : 'text-stone-300 hover:bg-forest-900'
                    }`}
                  >
                    <Icon className="w-4 h-4" />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
              {isAdmin && (
                <NavLink
                  to="/users"
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-sm font-medium ${
                      isActive ? 'bg-forest-800 text-white' : 'text-stone-300 hover:bg-forest-900'
                    }`
                  }
                >
                  <Settings className="w-4 h-4" />
                  <span>کاربران و تنظیمات</span>
                </NavLink>
              )}
            </nav>
            <div className="p-3 border-t border-forest-900">
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  void logout();
                }}
                className="w-full flex items-center justify-center gap-2 py-2 px-3 rounded-lg bg-forest-900 text-stone-200 text-xs font-medium"
              >
                <LogOut className="w-4 h-4" />
                <span>خروج از حساب</span>
              </button>
            </div>
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="bg-white border-b border-stone-200 px-4 lg:px-8 py-3 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              aria-label="بازکردن منو"
              className="lg:hidden p-2 rounded-lg border border-stone-200 text-stone-700 hover:bg-stone-50"
            >
              <Menu className="w-4 h-4" />
            </button>
            <span className="text-xs sm:text-sm text-stone-600 font-medium">
              سامانه پایش تغییرات پوشش گیاهی و اولویت‌بندی بازدید میدانی
            </span>
          </div>
          <div className="flex items-center gap-2 text-xs">
            <span className="px-3 py-1 rounded-full bg-forest-50 border border-forest-200 text-forest-900 font-semibold">
              {user ? ROLE_LABELS[user.role] : ''}
            </span>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-[1440px] w-full mx-auto overflow-x-hidden">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
