from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.exceptions import AppError
from app.db.session import get_db
from app.models.entities import DataFile, User
from app.services.file_service import resolve_storage_path

router = APIRouter(prefix="/files", tags=["Files"])


@router.get("/{file_id}/download", summary="دانلود امن فایل یا پیوست")
def download_file(
    file_id: int,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    data_file = db.get(DataFile, file_id)
    if not data_file:
        raise AppError("فایل مورد نظر یافت نشد.", status_code=404, code="FILE_NOT_FOUND")
    disk_path = resolve_storage_path(data_file.storage_key)
    if not disk_path.exists():
        raise AppError("فایل فیزیکی روی سرور یافت نشد.", status_code=404, code="STORAGE_FILE_MISSING")
    return FileResponse(
        path=disk_path,
        media_type=data_file.mime_type,
        filename=data_file.original_name,
    )
