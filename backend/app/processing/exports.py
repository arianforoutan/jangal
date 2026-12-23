import csv
import io
import json
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

DISCLAIMER_HEADER = (
    "سلب مسئولیت علمی: این گزارش خروجی ابزار پشتیبان تصمیم پایش بلوط زاگرس است؛ "
    "تغییرات شاخص به معنای تشخیص قطعی بیماری، آفت یا علت زوال نیست و تصمیم نهایی با کارشناس است."
)


def generate_csv_bytes(headers: list[tuple[str, str]], rows: list[dict[str, Any]], title: str) -> bytes:
    """Generates UTF-8-SIG (BOM) CSV so Persian text opens cleanly in Microsoft Excel."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([f"# {title}"])
    writer.writerow([f"# {DISCLAIMER_HEADER}"])
    writer.writerow([label for _, label in headers])
    for row in rows:
        writer.writerow([row.get(key, "") for key, _ in headers])
    return buf.getvalue().encode("utf-8-sig")


def generate_excel_bytes(headers: list[tuple[str, str]], rows: list[dict[str, Any]], title: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "گزارش پایش"
    ws.sheet_view.rightToLeft = True

    title_font = Font(name="Tahoma", size=12, bold=True, color="1F3726")
    disclaimer_font = Font(name="Tahoma", size=9, italic=True, color="7C2D12")
    header_font = Font(name="Tahoma", size=10, bold=True, color="FFFFFF")
    header_fill = PatternFill(start_color="2D5337", end_color="2D5337", fill_type="solid")
    cell_font = Font(name="Tahoma", size=10)

    ws.append([title])
    ws["A1"].font = title_font
    ws.append([DISCLAIMER_HEADER])
    ws["A2"].font = disclaimer_font
    ws.append([])

    ws.append([label for _, label in headers])
    header_row_idx = 4
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=header_row_idx, column=col_idx)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="right", vertical="center")

    for row in rows:
        ws.append([row.get(key, "") for key, _ in headers])

    for r_idx in range(header_row_idx + 1, ws.max_row + 1):
        for c_idx in range(1, len(headers) + 1):
            c = ws.cell(row=r_idx, column=c_idx)
            c.font = cell_font
            c.alignment = Alignment(horizontal="right", vertical="center")

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col[2:]), default=14)
        ws.column_dimensions[col[0].column_letter].width = min(max(max_len + 4, 14), 48)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def generate_anomalies_geojson_bytes(rows: list[dict[str, Any]]) -> bytes:
    features = []
    for r in rows:
        geom = r.get("_geom")
        if not geom:
            continue
        props = {k: v for k, v in r.items() if not k.startswith("_")}
        features.append({"type": "Feature", "properties": props, "geometry": geom})
    collection = {
        "type": "FeatureCollection",
        "metadata": {"disclaimer": DISCLAIMER_HEADER, "crs": "EPSG:4326"},
        "features": features,
    }
    return json.dumps(collection, ensure_ascii=False, indent=2).encode("utf-8")
