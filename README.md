# LeadHunter AI

**AI-powered B2B lead generation and outreach assistant, built with LangGraph.**

LeadHunter AI finds businesses in your niche, researches them, scores how well they fit your offer and writes personalised outreach. You review everything before anything is sent.

![LeadHunter AI demo](demo.jpg)

## Features

- **Lead discovery** with Google Places, with Tavily as a backup
- **Enrichment** from company websites (Firecrawl) and company data (Apollo)
- **AI scoring** from 1 to 10, with a reason for each score (Cohere)
- **Personalised drafts**: email and LinkedIn message for leads scoring 6 or higher
- **Human-in-the-loop review**: edit, approve or reject each lead
- **Draft list** with one-click **Open in Gmail**
- **CSV export** of approved leads

## How It Works

```mermaid
flowchart LR
    A[Search] --> B[Remove duplicates]
    B --> C[Enrich]
    C --> D{Score 6+?}
    D -- Yes --> E[Draft outreach]
    D -- No --> F[Rejected: low score]
    E --> G[Human review]
    G --> H[Gmail draft / CSV]
```

If no live results are available, clearly marked `[DEMO]` sample leads are used.

## Tech Stack

| Layer | Technology |
|---|---|
| Orchestration | LangGraph |
| LLM | Cohere `command-a-03-2025` |
| Data sources | Google Places, Tavily, Firecrawl, Apollo |
| UI | Gradio |
| Database | SQLite |
| Validation | Pydantic |

## Getting Started

### Prerequisites

- Python 3.10 or newer
- A Cohere API key (required)
- At least one search key: Google Places or Tavily
- Firecrawl and Apollo keys (optional, for richer data)

### Installation

```bash
git clone https://github.com/muhammadharis502205-beep/LeadHunter-AI.git
cd leadhunter-ai
python -m venv .venv
```

Activate the environment:

```bash
# Windows (PowerShell)
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### Configuration

Copy `.env.example` to `.env` and add your keys:

```env
COHERE_API_KEY=
GOOGLE_PLACES_API_KEY=
TAVILY_API_KEY=
FIRECRAWL_API_KEY=
APOLLO_API_KEY=
COHERE_MODEL=command-a-03-2025
```

### Run

```bash
python app.py
```

Open `http://127.0.0.1:7860` in your browser.

## Usage

1. **Search:** enter niche, location, lead limit, your offer and tone, then run the pipeline.
2. **Leads:** view and filter results, and export approved leads.
3. **Review:** edit, approve or reject pending drafts.
4. **Draft Email:** pick an approved business, edit the email and click **Draft an Email**.
5. **Open in Gmail:** use the link in the draft list, check the message and send it.

## Project Structure

```
├── app.py                  # Gradio UI (entry point)
├── requirements.txt
├── .env.example
├── data/
│   └── demo_fallback.json  # Sample leads
└── src/
    ├── models.py           # Pydantic schemas
    ├── scraper.py          # Discovery and enrichment
    ├── agents.py           # Scoring and outreach agents
    ├── workflow.py         # LangGraph pipeline
    └── repository.py       # SQLite storage and CSV export
```

## Responsible Use

- The app does **not** send emails automatically.
- Review every draft for accuracy and leftover placeholders.
- Follow the anti-spam and privacy laws that apply to your recipients, and honour opt-out requests.
- Never commit your `.env` file.

## Future Improvements

- Edit and delete saved email drafts
- Follow-up reminders
- Automated tests and deployment
