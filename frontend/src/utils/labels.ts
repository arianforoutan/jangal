export const ROLE_LABELS: Record<string, string> = {
  admin: 'مدیر سامانه',
  expert: 'کارشناس پایش جنگل',
  data_manager: 'کارشناس داده و GIS',
  viewer: 'ناظر سازمانی',
};

export const WORKFLOW_STATUS_LABELS: Record<string, string> = {
  new: 'جدید (بررسی‌نشده)',
  under_review: 'در حال بررسی',
  needs_field_visit: 'ارجاع به بازدید میدانی',
  field_visit_completed: 'بازدید میدانی انجام‌شده',
  approved: 'تأییدشده توسط کارشناس',
  rejected: 'ردشده (تغییر عادی / فصلی)',
  closed: 'بسته‌شده',
};

export const WORKFLOW_STATUS_STYLES: Record<string, string> = {
  new: 'bg-sky-50 text-sky-800 border-sky-200',
  under_review: 'bg-amber-50 text-amber-800 border-amber-200',
  needs_field_visit: 'bg-orange-50 text-orange-800 border-orange-300',
  field_visit_completed: 'bg-indigo-50 text-indigo-800 border-indigo-200',
  approved: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  rejected: 'bg-stone-100 text-stone-700 border-stone-300',
  closed: 'bg-stone-100 text-stone-600 border-stone-200',
};

export const VALIDATION_STATUS_LABELS: Record<string, string> = {
  pending: 'در انتظار بررسی',
  valid: 'معتبر',
  quarantined: 'نیازمند اصلاح فایل',
  invalid: 'فایل نامعتبر',
  unsupported_partial: 'فقط بررسی مشخصات پایه',
};

export const VALIDATION_STATUS_STYLES: Record<string, string> = {
  pending: 'bg-stone-100 text-stone-700 border-stone-200',
  valid: 'bg-emerald-50 text-emerald-800 border-emerald-200',
  quarantined: 'bg-amber-50 text-amber-900 border-amber-300',
  invalid: 'bg-rose-50 text-rose-800 border-rose-200',
  unsupported_partial: 'bg-sky-50 text-sky-800 border-sky-200',
};

export const QUALITY_LABELS: Record<string, string> = {
  high: 'مناسب',
  medium: 'قابل قبول',
  low: 'نیازمند احتیاط',
  insufficient: 'داده کافی نیست',
  unknown: 'نامشخص',
};

export const JOB_STATUS_LABELS: Record<string, string> = {
  queued: 'در صف انتظار',
  downloading: 'در حال دریافت تصاویر',
  processing: 'در حال اصلاح و پردازش تصاویر',
  running: 'در حال پردازش',
  completed: 'انجام‌شده',
  failed: 'ناموفق',
  cancelled: 'لغوشده',
  stopped_quality: 'متوقف به دلیل پوشش ابر بالا',
};

export const SCENE_DOWNLOAD_STATUS_LABELS: Record<string, string> = {
  discovered: 'آماده دریافت',
  queued: 'در صف دریافت',
  downloading: 'در حال دریافت تصویر',
  downloaded: 'دریافت‌شده',
  processed: 'آماده نمایش در نقشه',
  failed: 'خطا در دریافت یا پردازش',
  skipped_low_coverage: 'پوشش ناکافی محدوده',
};

export const RASTER_PRODUCT_LABELS: Record<string, string> = {
  RGB: 'تصویر واقعی (رنگ طبیعی)',
  FALSE_COLOR: 'تصویر رنگ کاذب (پوشش گیاهی)',
  NDVI: 'شاخص سبزینگی پوشش گیاهی (NDVI)',
  NDMI: 'شاخص رطوبت پوشش گیاهی (NDMI)',
  NDRE: 'شاخص شادابی برگ (NDRE)',
  TEMPORAL_CHANGE: 'نقشه تغییرات بین دو تاریخ',
};

export const METRIC_CHANGE_TYPE_LABELS: Record<string, string> = {
  NDVI: 'کاهش سبزینگی پوشش گیاهی',
  NDMI: 'کاهش رطوبت تاج‌پوشش',
  NDRE: 'کاهش شادابی برگ',
  CANOPY_CHANGE: 'تغییر تراکم تاج‌پوشش',
};

export const REVIEW_ACTION_LABELS: Record<string, string> = {
  start_review: 'شروع بررسی کارشناسی',
  approve: 'تأیید تغییر و ثبت برای پیگیری',
  reject: 'رد هشدار (تغییر فصلی یا خطای ابر)',
  request_more_info: 'نیاز به بررسی و داده تکمیلی',
  refer_field_visit: 'ارجاع برای بازدید میدانی',
  record_visit: 'ثبت نتیجه بازدید میدانی',
  close: 'بستن پرونده',
  reopen: 'بازگشایی پرونده',
  add_note: 'ثبت یادداشت کارشناسی',
};

export const VISIT_RESULT_LABELS: Record<string, string> = {
  decline_observed_biotic_suspected: 'مشاهده خشکیدگی — مشکوک به آفت یا بیماری (نیاز به آزمایشگاه)',
  decline_observed_abiotic_suspected: 'مشاهده خشکیدگی — عوامل محیطی و غیرزیستی',
  drought_stress_observed: 'مشاهده تنش خشکی و کم‌آبی فصلی',
  false_positive_phenology: 'بدون خشکیدگی (تغییر عادی فصلی یا سایه ابر)',
  logging_or_fire_damage: 'آسیب ناشی از آتش‌سوزی، قطع درخت یا چرای دام',
  no_significant_change: 'توده جنگلی سالم و بدون تغییر غیرعادی',
  inconclusive_needs_followup: 'نامشخص — نیازمند بازدید مجدد',
};

export const CANOPY_CONDITION_LABELS: Record<string, string> = {
  healthy: 'تاج‌پوشش سالم و شاداب',
  light_thinning: 'کم‌پشتی خفیف برگ‌ها',
  moderate_dieback: 'خشکیدگی متوسط سرشاخه‌ها',
  severe_dieback: 'خشکیدگی شدید تاج درختان',
};

export const SEVERITY_LABELS: Record<string, string> = {
  none: 'بدون آسیب',
  low: 'کم',
  moderate: 'متوسط',
  high: 'زیاد',
};

export const AUDIT_ACTION_LABELS: Record<string, string> = {
  AUTH_LOGIN_SUCCESS: 'ورود به سامانه',
  AUTH_LOGIN_FAILED: 'تلاش ناموفق ورود',
  AUTH_LOGOUT: 'خروج از سامانه',
  USER_CREATED: 'تعریف کاربر جدید',
  USER_UPDATED: 'ویرایش دسترسی کاربر',
  PROJECT_CREATED: 'ایجاد برنامه پایش جدید',
  PROJECT_UPDATED: 'ویرایش مشخصات برنامه پایش',
  PROJECT_SOFT_DELETED: 'بایگانی برنامه پایش',
  AREA_CREATED: 'ثبت محدوده جنگلی جدید',
  AREA_UPDATED: 'ویرایش مرز یا مشخصات محدوده جنگلی',
  SATELLITE_CATALOG_SEARCHED: 'جست‌وجوی تصاویر ماهواره‌ای Sentinel-2',
  SATELLITE_PROCESSING_JOB_CREATED: 'دریافت و اصلاح تصاویر ماهواره‌ای',
  SATELLITE_PROCESSING_JOB_CANCELLED: 'لغو پردازش تصاویر ماهواره‌ای',
  SATELLITE_ANALYSIS_CREATED: 'اجرای شناسایی تغییرات غیرعادی پوشش گیاهی',
  JOB_CANCELLED: 'لغو پردازش',
  DATASET_UPLOADED: 'بارگذاری فایل مکانی جدید',
  DATASET_REVALIDATED: 'بررسی مجدد فایل مکانی',
  DATASET_UPDATED: 'به‌روزرسانی مشخصات فایل مکانی',
  ANALYSIS_CREATED: 'اجرای تحلیل تغییرات',
  ANOMALY_REVIEW_RECORDED: 'ثبت نظر کارشناسی روی پهنه مشکوک',
  FIELD_VISIT_CREATED: 'ثبت نتیجه بازدید میدانی',
  VISIT_ATTACHMENT_UPLOADED: 'بارگذاری تصویر یا پیوست بازدید میدانی',
  REPORT_EXPORTED: 'دریافت فایل گزارش',
};

export function formatPriorityLevel(score: number): string {
  if (score >= 0.7) return 'اولویت بالا';
  if (score >= 0.45) return 'اولویت متوسط';
  return 'اولویت کم';
}

export function formatChangePercentOrDelta(changeValue: number, baselineValue?: number | null): string {
  if (baselineValue != null && Math.abs(baselineValue) >= 0.05) {
    const pct = Math.round((changeValue / Math.abs(baselineValue)) * 100);
    return `${pct > 0 ? '+' : ''}${pct.toLocaleString('fa-IR')}٪`;
  }
  return `${changeValue > 0 ? '+' : ''}${changeValue.toFixed(2)}`;
}

export function formatJalaliDateTime(iso?: string | null): string {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    return new Intl.DateTimeFormat('fa-IR', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    }).format(d);
  } catch {
    return iso;
  }
}

export function formatJalaliDate(iso?: string | null): string {
  if (!iso) return '—';
  try {
    const d = new Date(iso);
    return new Intl.DateTimeFormat('fa-IR', {
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    }).format(d);
  } catch {
    return iso;
  }
}

export function formatFileSize(bytes?: number | null): string {
  if (bytes == null) return '—';
  if (bytes < 1024) return `${bytes} بایت`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} کیلوبایت`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} مگابایت`;
}
