"""Gradio UI: run pipeline, review drafts (human-in-the-loop), export CSV."""
import html
import os
import tempfile
from urllib.parse import urlencode

import gradio as gr
from dotenv import load_dotenv

load_dotenv()

from src.models import EmailDraft, LeadStatus, SearchQuery  # noqa: E402
from src.repository import LeadRepository  # noqa: E402
from src.scraper import LeadScraperService  # noqa: E402
from src.workflow import build_graph  # noqa: E402

repo = LeadRepository()
graph = build_graph(repo)
HEADERS = ["Company", "Score", "Status", "Email", "Phone", "Website", "Reason"]


def table(status="ALL"):
    leads = repo.get_leads_by_status(None if status == "ALL" else LeadStatus(status))
    rows = [[l.company_name, l.score, l.status.value, l.email or "", l.phone or "",
             l.website_url, l.score_reason or ""] for l in leads]
    return gr.update(value=rows or [[""] * len(HEADERS)])


def pending():
    choices = [(f"{l.company_name} ({l.score}/10)", l.id)
               for l in repo.get_leads_by_status(LeadStatus.PENDING_REVIEW)]
    return gr.update(choices=choices, value=None)


def run(niche, location, limit, offer, tone):
    try:
        query = SearchQuery(niche=niche.strip(), location=location.strip(),
                            limit=int(limit), user_offer=offer.strip(), tone=tone)
    except ValueError:
        raise gr.Error("Fill in niche and location (2+ characters) and offer (5+ characters).")
    if not os.getenv("COHERE_API_KEY"):
        raise gr.Error("Add COHERE_API_KEY to .env and restart the app.")
    logs = ["Pipeline started..."]
    yield "\n".join(logs), gr.update(), gr.update()
    for chunk in graph.stream({"query": query}, {"recursion_limit": 50},
                              stream_mode="updates"):
        for update in chunk.values():
            logs += (update or {}).get("logs", [])
        yield "\n".join(logs), gr.update(), gr.update()
    yield "\n".join(logs + ["Done."]), table(), pending()


def export_csv():
    return repo.export_approved_csv(os.path.join(tempfile.mkdtemp(), "approved_leads.csv"))


def show_draft(lead_id):
    draft = repo.get_draft(lead_id) if lead_id else None
    return (draft.subject, draft.body, draft.linkedin_dm) if draft else ("", "", "")


def decide(status, lead_id, subject, body, dm):
    draft = repo.get_draft(lead_id) if lead_id else None
    if not draft:
        raise gr.Error("Select a pending lead first.")
    edited = (subject, body, dm) != (draft.subject, draft.body, draft.linkedin_dm)
    draft = draft.model_copy(update={"subject": subject, "body": body, "linkedin_dm": dm,
                                     "is_edited": draft.is_edited or edited})
    repo.update_status(lead_id, status, draft)
    gr.Info(f"Lead {status.value.lower()}")
    return pending(), table(), "", "", ""


DRAFT_HEADERS = ["Gmail", "Company", "To", "Subject", "Body", "Updated (UTC)"]
OPT_OUT = "\n\nIf you'd rather not hear from us, just reply STOP."


def approved():
    drafted = {d.lead_id for d in repo.list_email_drafts()}
    choices = [(l.company_name, l.id) for l in repo.get_leads_by_status(LeadStatus.APPROVED)
               if l.id not in drafted]
    return gr.update(choices=choices, value=None)


def draft_list():
    rows = [[gmail_link(d.to_email, d.subject, d.body), d.company_name, d.to_email, d.subject, d.body, f"{d.updated_at:%Y-%m-%d %H:%M}"]
            for d in repo.list_email_drafts()]
    return gr.update(value=rows or [[""] * len(DRAFT_HEADERS)])


def load_email(lead_id):
    """Saved email draft first, otherwise the approved AI draft."""
    if not lead_id:
        return "", "", ""
    saved = repo.get_email_draft(lead_id)
    if saved:
        return saved.to_email, saved.subject, saved.body
    lead = next((l for l in repo.get_leads_by_status(LeadStatus.APPROVED) if l.id == lead_id), None)
    ai = repo.get_draft(lead_id)
    return ((lead.email if lead else "") or "", ai.subject if ai else "",
            ai.body + OPT_OUT if ai else "")


def gmail_link(to, subject, body):
    if not (to or subject or body):
        return ""
    query = urlencode({"view": "cm", "fs": 1, "to": to.strip(), "su": subject, "body": body})
    url = html.escape(f"https://mail.google.com/mail/?{query}")
    return f'<a href="{url}" target="_blank" rel="noopener"><b>Open in Gmail ↗</b></a>'


def save_email(lead_id, to, subject, body):
    lead = next((l for l in repo.get_leads_by_status(LeadStatus.APPROVED) if l.id == lead_id), None)
    if not lead:
        raise gr.Error("Select an approved business first.")
    to = to.strip()
    if not LeadScraperService().validate_email(to):
        raise gr.Error("Enter a valid recipient email.")
    if not subject.strip() or not body.strip():
        raise gr.Error("Subject and body cannot be empty.")
    repo.save_email_draft(EmailDraft(lead_id=lead.id, company_name=lead.company_name,
                                     to_email=to, subject=subject.strip(), body=body))
    gr.Info("Saved to draft list")
    return draft_list(), approved()


with gr.Blocks(title="LeadHunter AI") as demo:
    gr.Markdown("# LeadHunter AI")
    with gr.Tab("Search"):
        with gr.Row():
            niche = gr.Textbox(label="Niche", placeholder="dental clinics")
            location = gr.Textbox(label="Location", placeholder="Lahore, Pakistan")
            limit = gr.Slider(1, 20, value=5, step=1, label="Lead limit")
        offer = gr.Textbox(label="Your offer", placeholder="Online appointment booking system")
        tone = gr.Dropdown(["Professional", "Friendly", "Direct"], value="Professional",
                           label="Tone")
        go = gr.Button("Run pipeline", variant="primary")
        log_box = gr.Textbox(label="Live logs", lines=10, interactive=False)
    with gr.Tab("Leads"):
        status_filter = gr.Dropdown(["ALL"] + [s.value for s in LeadStatus], value="ALL",
                                    label="Status")
        leads_table = gr.Dataframe(headers=HEADERS, interactive=False, wrap=True)
        export = gr.Button("Export approved leads")
        csv_file = gr.File(label="CSV file")
    with gr.Tab("Review"):
        picker = gr.Dropdown(label="Pending lead", choices=[])
        subject = gr.Textbox(label="Email subject")
        body = gr.Textbox(label="Email body", lines=8)
        dm = gr.Textbox(label="LinkedIn DM", lines=3)
        with gr.Row():
            approve = gr.Button("Approve", variant="primary")
            reject = gr.Button("Reject", variant="stop")

    with gr.Tab("Draft Email") as email_tab:
        business = gr.Dropdown(label="Approved business", choices=[])
        to_box = gr.Textbox(label="To (email)")
        subject_box = gr.Textbox(label="Subject")
        body_box = gr.Textbox(label="Body", lines=10)
        save_btn = gr.Button("Draft an Email", variant="primary")
        gmail = gr.HTML()
        gr.Markdown("### Draft list")
        drafts_table = gr.Dataframe(headers=DRAFT_HEADERS, datatype=["html"] + ["str"] * 5,
                                    column_widths=[150, 200, 220, 250, 400, 150],
                                    interactive=False, wrap=True)

    email_fields = [to_box, subject_box, body_box]
    email_tab.select(approved, None, business)
    email_tab.select(draft_list, None, drafts_table)
    business.input(load_email, business, email_fields)
    for box in email_fields:
        box.change(gmail_link, email_fields, gmail)
    save_btn.click(save_email, [business, *email_fields], [drafts_table, business])

    go.click(run, [niche, location, limit, offer, tone], [log_box, leads_table, picker],
             concurrency_limit=1)
    status_filter.change(table, status_filter, leads_table)
    picker.change(show_draft, picker, [subject, body, dm])
    fields, outputs = [picker, subject, body, dm], [picker, leads_table, subject, body, dm]
    approve.click(lambda *a: decide(LeadStatus.APPROVED, *a), fields, outputs)
    reject.click(lambda *a: decide(LeadStatus.REJECTED, *a), fields, outputs)
    export.click(export_csv, None, csv_file)
    demo.load(table, None, leads_table)
    demo.load(pending, None, picker)

if __name__ == "__main__":
    demo.queue().launch()
