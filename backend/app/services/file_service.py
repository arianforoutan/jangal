import hashlib
import mimetypes
from pathlib import Path, PurePosixPath
import re
from typing import Optional
import uuid
import zipfile

from fastapi import UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.models.entities import DataFile, User

SAFE_FILENAME_RE = re.compile(r"[^\w.\-\u0600-\u06FF ]+", re.UNICODE)


def sanitize_original_filename(raw_name: Optional[str]) -> tuple[str, str]:
    if not raw_name:
        raise AppError("نام فایل مشخص نشده است.", status_code=400, code="MISSING_FILENAME")

    # Strip directory components across both POSIX and Windows separators
    leaf = raw_name.replace("\\", "/").split("/")[-1].strip()
    leaf = SAFE_FILENAME_RE.sub("_", leaf)
    if not leaf or leaf in {".", ".."} or ".." in leaf:
        raise AppError("نام فایل نامعتبر یا غیرمجاز است.", status_code=400, code="UNSAFE_FILENAME")

    parts = leaf.rsplit(".", 1)
    if len(parts) < 2 or not parts[1]:
        raise AppError("فایل بارگذاری‌شده باید پسوند معتبر داشته باشد.", status_code=400, code="MISSING_EXTENSION")

    ext = parts[1].lower().strip()
    settings = get_settings()
    if ext not in settings.allowed_extensions_set:
        raise AppError(
            f"پسوند فایل '.{ext}' مجاز نیست. فرمت‌های مجاز: {', '.join(sorted(settings.allowed_extensions_set))}",
            status_code=400,
            code="DISALLOWED_EXTENSION",
        )
    return leaf[:240], ext


def get_storage_root() -> Path:
    settings = get_settings()
    root = Path(settings.STORAGE_DIR).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_storage_path(storage_key: str) -> Path:
    if not storage_key or "/" in storage_key or "\\" in storage_key or ".." in storage_key:
        raise AppError("کلید ذخیره‌سازی فایل نامعتبر است.", status_code=400, code="INVALID_STORAGE_KEY")
    root = get_storage_root()
    target = (root / storage_key).resolve()
    if not target.is_relative_to(root):
        raise AppError("مسیر فایل خارج از محدوده مجاز ذخیره‌سازی است.", status_code=403, code="PATH_TRAVERSAL_BLOCKED")
    return target


def inspect_zip_safety(zip_path: Path, max_uncompressed_bytes: int, max_members: int = 35) -> list[str]:
    """Validates a ZIP archive against path traversal (Zip Slip) and decompression bombs (PRD 6-5)."""
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            infos = zf.infolist()
            if not infos:
                raise AppError("فایل فشرده خالی است.", status_code=400, code="EMPTY_ZIP")
            if len(infos) > max_members:
                raise AppError(
                    f"تعداد فایل‌های درون آرشیو بیش از سقف مجاز ({max_members}) است.",
                    status_code=400,
                    code="ZIP_TOO_MANY_FILES",
                )
            total_size = 0
            member_names: list[str] = []
            for info in infos:
                norm_name = info.filename.replace("\\", "/")
                p = PurePosixPath(norm_name)
                if p.is_absolute() or ".." in p.parts:
                    raise AppError(
                        "مسیر ناامن (Path Traversal) در محتوای فایل فشرده شناسایی و مسدود شد.",
                        status_code=400,
                        code="UNSAFE_ZIP_PATH",
                    )
                total_size += info.file_size
                if total_size > max_uncompressed_bytes:
                    raise AppError(
                        "حجم بازشده فایل فشرده بیش از سقف مجاز ایمنی است.",
                        status_code=400,
                        code="ZIP_SIZE_EXCEEDED",
                    )
                if not info.is_dir():
                    member_names.append(norm_name)
            return member_names
    except zipfile.BadZipFile as exc:
        raise AppError("ساختار فایل فشرده (.zip) آسیب‌دیده یا نامعتبر است.", status_code=400, code="CORRUPT_ZIP") from exc


def save_upload_file(
    db: Session,
    upload: UploadFile,
    actor: Optional[User],
    allowed_extensions_override: Optional[set[str]] = None,
) -> tuple[DataFile, Path, bool]:
    """
    Streams an UploadFile safely to UUID-keyed local storage, checks size and ZIP safety,
    and returns (DataFile, disk_path, is_duplicate_checksum).
    """
    settings = get_settings()
    clean_name, ext = sanitize_original_filename(upload.filename)
    if allowed_extensions_override and ext not in allowed_extensions_override:
        raise AppError(
            f"فرمت '.{ext}' برای این بخش مجاز نیست.",
            status_code=400,
            code="INVALID_FILE_TYPE",
        )

    storage_key = f"{uuid.uuid4().hex}.{ext}"
    dest_path = resolve_storage_path(storage_key)

    max_bytes = settings.max_upload_bytes
    hasher = hashlib.sha256()
    total_bytes = 0

    try:
        upload.file.seek(0)
        with dest_path.open("wb") as out_f:
            while True:
                chunk = upload.file.read(64 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    out_f.close()
                    dest_path.unlink(missing_ok=True)
                    raise AppError(
                        f"حجم فایل بیش از سقف مجاز ({settings.MAX_UPLOAD_SIZE_MB} مگابایت) است.",
                        status_code=413,
                        code="FILE_TOO_LARGE",
                    )
                hasher.update(chunk)
                out_f.write(chunk)

        if total_bytes == 0:
            dest_path.unlink(missing_ok=True)
            raise AppError("فایل بارگذاری‌شده خالی است.", status_code=400, code="EMPTY_FILE")

        if ext == "zip":
            inspect_zip_safety(dest_path, max_uncompressed_bytes=max_bytes * 3)

    except AppError:
        dest_path.unlink(missing_ok=True)
        raise
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        raise AppError("خطا در ذخیره‌سازی امن فایل.", status_code=500, code="STORAGE_WRITE_ERROR") from exc

    checksum = hasher.hexdigest()
    existing_same_hash = db.scalar(select(DataFile).where(DataFile.checksum_sha256 == checksum))
    is_duplicate = existing_same_hash is not None

    guessed_mime, _ = mimetypes.guess_type(clean_name)
    mime_type = upload.content_type or guessed_mime or "application/octet-stream"

    data_file = DataFile(
        original_name=clean_name,
        storage_key=storage_key,
        mime_type=mime_type[:120],
        extension=ext,
        size_bytes=total_bytes,
        checksum_sha256=checksum,
        uploaded_by_id=actor.id if actor else None,
    )
    db.add(data_file)
    db.flush()
    return data_file, dest_path, is_duplicate
