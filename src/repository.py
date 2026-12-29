"""LeadRepository: SQLite CRUD and CSV export."""
import csv
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

from .models import EmailDraft, Lead, LeadStatus, OutreachDraft, now

ROOT = Path(__file__).resolve().parent.parent
LEAD_COLS = list(Lead.model_fields)
DRAFT_COLS = list(OutreachDraft.model_fields)
EMAIL_COLS = list(EmailDraft.model_fields)


def safe_cell(value):
    """Stops spreadsheet formula injection from scraped or generated text."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


class LeadRepository:
    def __init__(self, db_path: str = str(ROOT / "data" / "leads.db")):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute(f"CREATE TABLE IF NOT EXISTS leads ({','.join(LEAD_COLS)}, PRIMARY KEY(id))")
            db.execute(f"CREATE TABLE IF NOT EXISTS drafts ({','.join(DRAFT_COLS)}, "
                       "PRIMARY KEY(lead_id))")
            db.execute(f"CREATE TABLE IF NOT EXISTS email_drafts ({','.join(EMAIL_COLS)}, "
                       "PRIMARY KEY(lead_id))")

    @contextmanager
    def _db(self):
        conn = sqlite3.connect(self.db_path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            with conn:  # commit or rollback
                yield conn
        finally:
            conn.close()

    def _upsert(self, db, table: str, model):
        data = model.model_dump(mode="json")
        db.execute(f"INSERT OR REPLACE INTO {table} ({','.join(data)}) "
                   f"VALUES ({','.join('?' * len(data))})", list(data.values()))

    def exists(self, lead_id: str) -> bool:
        with self._db() as db:
            return db.execute("SELECT 1 FROM leads WHERE id=?", (lead_id,)).fetchone() is not None

    def save_lead(self, lead: Lead, draft: Optional[OutreachDraft] = None) -> bool:
        with self._db() as db:
            self._upsert(db, "leads", lead)
            if draft:
                self._upsert(db, "drafts", draft)
        return True

    def get_draft(self, lead_id: str) -> Optional[OutreachDraft]:
        with self._db() as db:
            row = db.execute("SELECT * FROM drafts WHERE lead_id=?", (lead_id,)).fetchone()
        return OutreachDraft(**dict(row)) if row else None

    def save_email_draft(self, draft: EmailDraft) -> bool:
        with self._db() as db:
            self._upsert(db, "email_drafts", draft)
        return True

    def get_email_draft(self, lead_id: str) -> Optional[EmailDraft]:
        with self._db() as db:
            row = db.execute("SELECT * FROM email_drafts WHERE lead_id=?", (lead_id,)).fetchone()
        return EmailDraft(**dict(row)) if row else None

    def list_email_drafts(self) -> list[EmailDraft]:
        with self._db() as db:
            rows = db.execute("SELECT * FROM email_drafts ORDER BY updated_at DESC").fetchall()
        return [EmailDraft(**dict(r)) for r in rows]

    def update_status(self, lead_id: str, status: LeadStatus,
                      edited_draft: Optional[OutreachDraft] = None) -> bool:
        with self._db() as db:
            found = db.execute("UPDATE leads SET status=? WHERE id=?",
                               (status.value, lead_id)).rowcount == 1
            if found and edited_draft:
                self._upsert(db, "drafts",
                             edited_draft.model_copy(update={"updated_at": now()}))
        return found

    def get_leads_by_status(self, status: Optional[LeadStatus] = None) -> list[Lead]:
        sql, args = "SELECT * FROM leads", ()
        if status:
            sql, args = sql + " WHERE status=?", (status.value,)
        with self._db() as db:
            rows = db.execute(sql + " ORDER BY score DESC, created_at DESC", args).fetchall()
        return [Lead(**dict(r)) for r in rows]

    def export_approved_csv(self, output_path: str = str(ROOT / "data" / "approved_leads.csv")) -> str:
        cols = ["company_name", "website_url", "email", "phone", "score",
                "subject", "body", "linkedin_dm"]
        with open(output_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(cols)
            for lead in self.get_leads_by_status(LeadStatus.APPROVED):
                draft = self.get_draft(lead.id)
                row = {**lead.model_dump(), **(draft.model_dump() if draft else {})}
                writer.writerow([safe_cell(row.get(c)) for c in cols])
        return output_path
