# LeadHunter AI
LangGraph B2B lead generation with human review. It drafts messages; it does not send them.

## Run
1. `python -m venv .venv` then activate it
2. `pip install -r requirements.txt`
3. Put your keys in `.env`
4. `python app.py` and open the link shown

## Flow
Google Places (Tavily if it fails) -> dedupe -> per lead: Firecrawl + Apollo -> Cohere score
-> score >= 6: draft, PENDING_REVIEW; else REJECTED_LOW_SCORE -> you approve/reject -> CSV.

Missing keys only disable that source (Cohere is required for scoring).
Leads marked [DEMO] are fake sample data.
