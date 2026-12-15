"""Read and write inventory and sales spreadsheets (CSV or Excel)."""

import csv
import io
from datetime import datetime, timezone

from fastapi import HTTPException
from fastapi.responses import Response
from openpyxl import Workbook, load_workbook

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def read_upload(filename: str, content: bytes) -> list[dict]:
    """Turn a CSV or xlsx upload into a list of row dicts."""
    name = (filename or "").lower()
    if name.endswith(".csv"):
        text = content.decode("utf-8-sig")
        return [dict(row) for row in csv.DictReader(io.StringIO(text))]
    if name.endswith(".xlsx"):
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        sheet = workbook.active
        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            return []
        headers = ["" if cell is None else str(cell).strip() for cell in rows[0]]
        parsed = []
        for row in rows[1:]:
            if row is None or all(cell is None or str(cell).strip() == "" for cell in row):
                continue
            parsed.append({headers[i]: "" if i >= len(row) or row[i] is None else row[i] for i in range(len(headers))})
        return parsed
    raise HTTPException(status_code=400, detail="Upload a .csv or .xlsx file")


def as_int(value, label: str) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{label} must be a number")


def as_float(value, label: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{label} must be a number")


def as_datetime(value) -> datetime:
    """Accept an Excel datetime or an ISO timestamp. Blank means now."""
    if value is None or value == "":
        return datetime.now(timezone.utc)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    text = str(value).strip().replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Bad sold_at value: {value}")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def spreadsheet_response(rows: list[dict], columns: list[str], filename: str, fmt: str) -> Response:
    """Build a CSV or xlsx download."""
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=columns)
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})
        body = buffer.getvalue().encode()
        media = "text/csv"
        download_name = f"{filename}.csv"
    elif fmt == "xlsx":
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(columns)
        for row in rows:
            sheet.append([row.get(column, "") for column in columns])
        binary = io.BytesIO()
        workbook.save(binary)
        body = binary.getvalue()
        media = XLSX_TYPE
        download_name = f"{filename}.xlsx"
    else:
        raise HTTPException(status_code=400, detail="format must be csv or xlsx")
    return Response(
        content=body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
    )
