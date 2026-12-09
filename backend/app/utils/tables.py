"""CSV / XLSX upload parsing for the bulk import endpoints."""
import csv
import io


def parse_table(filename: str, raw: bytes) -> list[dict]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        header = [str(h or "").strip().lower() for h in next(it)]
        return [{header[i]: ("" if v is None else str(v)) for i, v in enumerate(r) if i < len(header)}
                for r in it if any(v is not None for v in r)]
    text = raw.decode("utf-8-sig")
    return [{(k or "").strip().lower(): (v or "") for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]
