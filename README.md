# Mail → Obligations (MVP)

Small **workflow** demo: upload a PDF or photo of mail → structured extraction (sender, amounts, due dates, urgency, action items) → JSON archive on disk + optional **`.ics`** download for calendar apps.

## Setup

```powershell
cd mail-obligations-mvp
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and set `OPENAI_API_KEY`. Without a key, the app runs in **demo mode** with placeholder extraction so you can still click through the UI.

## Run

```powershell
cd mail-obligations-mvp
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/

## How it works

- **PDF**: PyMuPDF extracts text (up to 8 pages). If text is very short (typical scan), the first page is rendered to PNG and sent to the model as **vision**.
- **Images**: Sent as vision with the correct `data:` MIME type.
- **Extraction**: OpenAI JSON mode → validated `MailExtraction` schema.
- **Archive**: Each run writes `data/archive/<id>_<filename>.json`.
- **Calendar**: `.ics` includes all **ISO `YYYY-MM-DD`** due dates from `due_dates` and from `action_items[].due_date`.

## Product disclaimer

This is a prototype. **Do not rely on it for legal, tax, or medical deadlines** without human review and proper compliance (retention, encryption, BAA, etc.) for your customer segment.
