"""Gradio UI: run pipeline, review drafts (human-in-the-loop), export CSV."""
import os
import tempfile

import gradio as gr
from dotenv import load_dotenv

load_dotenv()

from src.models import LeadStatus, SearchQuery  # noqa: E402
from src.repository import LeadRepository  # noqa: E402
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
