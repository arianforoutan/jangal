import React, { useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Database,
  FileWarning,
  Info,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import {
  formatPriorityLevel,
  QUALITY_LABELS,
  VALIDATION_STATUS_LABELS,
  VALIDATION_STATUS_STYLES,
  WORKFLOW_STATUS_LABELS,
  WORKFLOW_STATUS_STYLES,
} from '../../utils/labels';

export const EMPTY_DATA_MESSAGE = 'هنوز داده‌ای ثبت نشده است';

export const LoadingState: React.FC<{ message?: string }> = ({ message = 'در حال دریافت اطلاعات...' }) => (
  <div className="flex flex-col items-center justify-center py-16 px-4 bg-white border border-stone-200 rounded-xl shadow-sm">
    <Loader2 className="w-7 h-7 text-forest-700 animate-spin mb-3" />
    <p className="text-sm font-medium text-stone-700">{message}</p>
  </div>
);

export const EmptyState: React.FC<{
  title?: string;
  description?: string;
  action?: React.ReactNode;
}> = ({ title = EMPTY_DATA_MESSAGE, description, action }) => (
  <div className="flex flex-col items-center justify-center py-14 px-6 bg-white border border-stone-200 rounded-xl shadow-sm text-center">
    <div className="w-11 h-11 rounded-full bg-stone-100 border border-stone-200 flex items-center justify-center mb-3 text-stone-500">
      <Database className="w-5 h-5" />
    </div>
    <h3 className="text-base font-bold text-stone-800">{title}</h3>
    {description && <p className="text-sm text-stone-600 mt-1.5 max-w-md leading-relaxed">{description}</p>}
    {action && <div className="mt-4">{action}</div>}
  </div>
);

export const ErrorState: React.FC<{
  message: string;
  onRetry?: () => void;
}> = ({ message, onRetry }) => (
  <div className="flex flex-col items-center justify-center py-12 px-6 bg-rose-50/70 border border-rose-200 rounded-xl shadow-sm text-center">
    <FileWarning className="w-8 h-8 text-rose-700 mb-2" />
    <h3 className="text-sm font-bold text-rose-900">خطا در دریافت اطلاعات</h3>
    <p className="text-sm text-rose-800 mt-1 max-w-lg leading-relaxed">{message}</p>
    {onRetry && (
      <button
        type="button"
        onClick={onRetry}
        className="mt-4 inline-flex items-center gap-1.5 px-4 py-2 text-xs font-semibold bg-white text-rose-800 border border-rose-300 rounded-lg hover:bg-rose-50"
      >
        <RefreshCw className="w-3.5 h-3.5" />
        تلاش دوباره
      </button>
    )}
  </div>
);

export const SuccessBanner: React.FC<{ message: string; onClose?: () => void }> = ({ message, onClose }) => (
  <div className="flex items-center justify-between gap-3 px-4 py-3 bg-emerald-50 border border-emerald-200 text-emerald-950 rounded-lg text-sm">
    <div className="flex items-center gap-2">
      <CheckCircle2 className="w-4 h-4 text-emerald-700 shrink-0" />
      <span className="font-medium">{message}</span>
    </div>
    {onClose && (
      <button type="button" onClick={onClose} className="text-xs text-emerald-800 hover:text-emerald-950 font-semibold">
        بستن
      </button>
    )}
  </div>
);

export const WorkflowStatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const style = WORKFLOW_STATUS_STYLES[status] || 'bg-stone-100 text-stone-700 border-stone-200';
  return (
    <span className={`inline-flex items-center px-2.5 py-1 text-xs font-medium border rounded-md ${style}`}>
      {WORKFLOW_STATUS_LABELS[status] || status}
    </span>
  );
};

export const ValidationStatusBadge: React.FC<{ status: string }> = ({ status }) => {
  const style = VALIDATION_STATUS_STYLES[status] || 'bg-stone-100 text-stone-700 border-stone-200';
  return (
    <span className={`inline-flex items-center px-2.5 py-1 text-xs font-medium border rounded-md ${style}`}>
      {VALIDATION_STATUS_LABELS[status] || status}
    </span>
  );
};

export const PriorityBadge: React.FC<{ score: number; label?: string; showScore?: boolean }> = ({
  score,
  showScore = false,
}) => {
  let cls = 'bg-stone-100 text-stone-800 border-stone-300';
  if (score >= 0.7) cls = 'bg-rose-50 text-rose-900 border-rose-300';
  else if (score >= 0.45) cls = 'bg-amber-50 text-amber-900 border-amber-300';

  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold border rounded-md ${cls}`}>
      <span>{formatPriorityLevel(score)}</span>
      {showScore && <span className="ltr-num font-mono text-[11px] opacity-80">({score.toFixed(2)})</span>}
    </span>
  );
};

export const QualityBadge: React.FC<{ level: string }> = ({ level }) => {
  let cls = 'bg-stone-100 text-stone-700 border-stone-200';
  if (level === 'high') cls = 'bg-emerald-50 text-emerald-800 border-emerald-200';
  else if (level === 'medium') cls = 'bg-sky-50 text-sky-800 border-sky-200';
  else if (level === 'low' || level === 'insufficient') cls = 'bg-amber-50 text-amber-900 border-amber-300';

  return (
    <span className={`inline-flex items-center px-2.5 py-1 text-xs font-medium border rounded-md ${cls}`}>
      {QUALITY_LABELS[level] || level}
    </span>
  );
};

export const DecisionSupportNote: React.FC = () => (
  <div className="flex items-center gap-2 px-3.5 py-2.5 bg-forest-50/80 border border-forest-200 rounded-lg text-xs text-forest-900">
    <Info className="w-4 h-4 text-forest-700 shrink-0" />
    <span>
      نتایج پایش ماهواره‌ای راهنمای اولویت‌بندی بازدید هستند و تشخیص نهایی علت تغییر پوشش گیاهی بر عهده کارشناس در بازدید میدانی است.
    </span>
  </div>
);

export const DetailsDisclosure: React.FC<{
  title?: string;
  defaultOpen?: boolean;
  children: React.ReactNode;
}> = ({ title = 'جزئیات بیشتر', defaultOpen = false, children }) => {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div className="bg-white border border-stone-200 rounded-xl overflow-hidden shadow-sm">
      <button
        type="button"
        onClick={() => setOpen((prev) => !prev)}
        className="w-full px-4 py-3 flex items-center justify-between text-right text-xs font-semibold text-stone-700 hover:bg-stone-50 transition-colors"
      >
        <span>{title}</span>
        {open ? <ChevronUp className="w-4 h-4 text-stone-500" /> : <ChevronDown className="w-4 h-4 text-stone-500" />}
      </button>
      {open && <div className="px-4 pb-4 pt-3 border-t border-stone-100">{children}</div>}
    </div>
  );
};

export const PageHeader: React.FC<{
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}> = ({ title, subtitle, actions }) => (
  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 pb-3.5 border-b border-stone-200">
    <div>
      <h1 className="text-xl font-bold text-stone-900 leading-snug">{title}</h1>
      {subtitle && <p className="text-xs sm:text-sm text-stone-600 mt-1">{subtitle}</p>}
    </div>
    {actions && <div className="flex flex-wrap items-center gap-2 shrink-0">{actions}</div>}
  </div>
);
