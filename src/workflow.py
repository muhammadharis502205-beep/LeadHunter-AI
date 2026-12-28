"""LangGraph orchestrator (Activity and Sequence Diagrams)."""
from langgraph.graph import END, START, StateGraph

from .agents import LeadScoringAgent, OutreachAgent
from .models import LeadStatus, PipelineState
from .repository import LeadRepository
from .scraper import LeadScraperService

THRESHOLD = 6


def build_graph(repo=None, scraper=None, scorer=None, writer=None):
    repo = repo or LeadRepository()
    scraper = scraper or LeadScraperService()
    scorer = scorer or LeadScoringAgent()
    writer = writer or OutreachAgent()

    def source(state: PipelineState):
        leads, logs = scraper.fetch_and_scrape(state.query)
        if leads:
            return {"raw_leads": leads, "logs": logs}
        return {"raw_leads": scraper.load_demo_fallback()[: state.query.limit],
                "used_fallback": True,
                "logs": logs + ["No live results: using DEMO data (not real companies)"]}

    def clean(state: PipelineState):
        unique = scraper.deduplicate(state.raw_leads)
        fresh = [l for l in unique if not repo.exists(l.id)]
        fresh = [l if not l.email or scraper.validate_email(l.email)
                 else l.model_copy(update={"email": None}) for l in fresh]
        return {"raw_leads": fresh,
                "logs": [f"{len(fresh)} new leads ({len(unique) - len(fresh)} already saved)"]}

    def process(state: PipelineState):
        """Enrich and score one lead; then draft it or save it as low score."""
        lead = state.raw_leads[state.index]
        update = {"index": state.index + 1}
        logs = []
        try:
            lead, logs = scraper.enrich(lead)
            lead = scorer.score_lead(lead, state.query.user_offer)
            logs.append(f"{lead.company_name}: score {lead.score}/10")
            if lead.score >= THRESHOLD:
                draft = writer.generate_draft(lead, state.query.user_offer, state.query.tone)
                lead = lead.model_copy(update={"status": LeadStatus.PENDING_REVIEW})
                repo.save_lead(lead, draft)
                update |= {"qualified_leads": [lead], "drafts": [draft]}
            else:
                lead = lead.model_copy(update={"status": LeadStatus.REJECTED_LOW_SCORE})
                repo.save_lead(lead)
        except Exception as e:  # not saved, so the next run retries it
            logs.append(f"Skipped {lead.company_name}: {type(e).__name__}")
        return update | {"logs": logs}

    def more(state: PipelineState):
        return "process" if state.index < len(state.raw_leads) else END

    g = StateGraph(PipelineState)
    g.add_node("source", source)
    g.add_node("clean", clean)
    g.add_node("process", process)
    g.add_edge(START, "source")
    g.add_edge("source", "clean")
    g.add_conditional_edges("clean", more, ["process", END])
    g.add_conditional_edges("process", more, ["process", END])
    return g.compile()
