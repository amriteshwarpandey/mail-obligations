import json
import re
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse

from app.config import settings
from app.extract import extract_from_document
from app.models import MailExtraction

app = FastAPI(title="Mail Obligations MVP", version="0.1.0")

STATIC = Path(__file__).resolve().parent.parent / "static"
DATA = settings.data_dir
ARCHIVE = DATA / "archive"
ARCHIVE.mkdir(parents=True, exist_ok=True)


def _slug(s: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "-", s).strip("-")
    return s[:80] or "upload"


def _ics_text(s: str) -> str:
    return (
        s.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace("\r", "")
        .replace(",", "\\,")
        .replace(";", "\\;")
    )


def _parse_iso_date(d: str) -> str | None:
    d = (d or "").strip()[:10]
    if len(d) == 10 and d[4] == "-" and d[7] == "-":
        try:
            datetime.strptime(d, "%Y-%m-%d")
            return d
        except ValueError:
            return None
    return None


def build_ics(extraction: MailExtraction, filename: str) -> str:
    """Minimal iCalendar for due_dates and action_items with ISO dates."""
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//mail-obligations-mvp//EN",
        "CALSCALE:GREGORIAN",
        "X-WR-CALNAME:Mail obligations",
    ]
    uid_base = uuid.uuid4().hex[:12]
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")

    idx = 0
    for d in extraction.due_dates:
        iso = _parse_iso_date(d)
        if not iso:
            continue
        idx += 1
        dt = iso.replace("-", "")
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid_base}-due-{idx}@mail-obligations.local",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{dt}",
            f"SUMMARY:Due: {_ics_text(_slug(filename))}",
            f"DESCRIPTION:{_ics_text(extraction.summary[:2000])}",
            "END:VEVENT",
        ]
    for i, a in enumerate(extraction.action_items):
        iso = _parse_iso_date(a.due_date or "")
        if not iso:
            continue
        idx += 1
        dt = iso.replace("-", "")
        lines += [
            "BEGIN:VEVENT",
            f"UID:{uid_base}-act-{i}@mail-obligations.local",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{dt}",
            f"SUMMARY:{_ics_text(a.title[:200])}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


@app.get("/")
def index() -> FileResponse:
    index_path = STATIC / "index.html"
    if not index_path.exists():
        raise HTTPException(500, "static/index.html missing")
    return FileResponse(index_path)


@app.post("/api/extract")
async def api_extract(file: UploadFile = File(...)) -> dict:
    raw = await file.read()
    if not raw:
        raise HTTPException(400, "Empty file")
    mime = file.content_type or "application/octet-stream"
    name = file.filename or "upload"
    try:
        result = extract_from_document(filename=name, mime=mime, raw=raw)
    except Exception as e:
        raise HTTPException(502, f"Extraction failed: {e}") from e

    rec_id = uuid.uuid4().hex[:16]
    stem = _slug(Path(name).name)
    out = {
        "id": rec_id,
        "filename": name,
        "mime": mime,
        "extraction": result.model_dump(),
        "demo_mode": not bool(settings.openai_api_key),
    }
    payload_path = ARCHIVE / f"{rec_id}_{stem}.json"
    payload_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


@app.get("/api/archive")
def api_archive() -> list[dict]:
    rows: list[dict] = []
    for p in sorted(ARCHIVE.glob("*.json"), reverse=True)[:50]:
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            rows.append(
                {
                    "id": data.get("id"),
                    "filename": data.get("filename"),
                    "saved_at": datetime.fromtimestamp(p.stat().st_mtime).isoformat() + "Z",
                    "urgency": (data.get("extraction") or {}).get("urgency"),
                }
            )
        except (OSError, json.JSONDecodeError):
            continue
    return rows


@app.get("/api/archive/{rec_id}")
def api_archive_item(rec_id: str) -> dict:
    matches = list(ARCHIVE.glob(f"{rec_id}_*.json"))
    if not matches:
        raise HTTPException(404, "Not found")
    return json.loads(matches[0].read_text(encoding="utf-8"))


@app.get("/api/archive/{rec_id}/calendar.ics")
def api_archive_ics(rec_id: str) -> PlainTextResponse:
    data = api_archive_item(rec_id)
    ext = MailExtraction.model_validate(data["extraction"])
    body = build_ics(ext, data.get("filename") or "mail")
    return PlainTextResponse(
        content=body,
        media_type="text/calendar; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{rec_id}.ics"'},
    )

