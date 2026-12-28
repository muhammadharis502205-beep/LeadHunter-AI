"""LeadScraperService: Places -> Tavily -> demo; Firecrawl + Apollo enrichment."""
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import requests

from .models import Lead, SearchQuery

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
ASSET_ENDINGS = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp")
# Directory / social sites are not companies we can pitch.
BLOCKED = ("facebook.com", "instagram.com", "linkedin.com", "yelp.", "youtube.com",
           "wikipedia.org", "tripadvisor.", "yellowpages.", "reddit.com")
DEMO_FILE = Path(__file__).resolve().parent.parent / "data" / "demo_fallback.json"


def domain_of(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def make_id(name: str, url: str, location: str) -> str:
    key = domain_of(url) or f"{name}|{location}".lower()
    return hashlib.sha1(key.encode()).hexdigest()[:12]


class LeadScraperService:
    def fetch_and_scrape(self, query: SearchQuery) -> tuple[list[Lead], list[str]]:
        """Returns (leads, logs). Each source fails independently."""
        logs: list[str] = []
        for name, source in (("Google Places", self._places), ("Tavily", self._tavily)):
            try:
                leads = source(query)
                logs.append(f"{name}: {len(leads)} companies found")
                if leads:
                    return leads[: query.limit], logs
            except Exception as e:  # any provider error moves to the next source
                logs.append(f"{name} failed: {type(e).__name__}")
        return [], logs

    def _places(self, q: SearchQuery) -> list[Lead]:
        r = requests.post(
            "https://places.googleapis.com/v1/places:searchText",
            headers={
                "X-Goog-Api-Key": os.environ["GOOGLE_PLACES_API_KEY"],
                "X-Goog-FieldMask": "places.displayName,places.websiteUri,"
                                    "places.nationalPhoneNumber,places.formattedAddress",
            },
            json={"textQuery": f"{q.niche} in {q.location}", "pageSize": q.limit},
            timeout=20,
        )
        r.raise_for_status()
        leads = []
        for p in r.json().get("places", []):
            name = p.get("displayName", {}).get("text")
            if name:
                url = p.get("websiteUri", "")
                address = p.get("formattedAddress", "")
                leads.append(Lead(id=make_id(name, url, address), company_name=name,
                                  website_url=url, phone=p.get("nationalPhoneNumber"),
                                  summary=f"{q.niche}. Address: {address}"))
        return leads

    def _tavily(self, q: SearchQuery) -> list[Lead]:
        from tavily import TavilyClient

        res = TavilyClient(api_key=os.environ["TAVILY_API_KEY"]).search(
            f"{q.niche} company official website {q.location}",
            max_results=min(q.limit * 2, 20))
        leads = []
        for item in res.get("results", []):
            url = item.get("url", "")
            if not url or any(b in domain_of(url) for b in BLOCKED):
                continue
            name = re.split(r"\s[|\-–]\s", item.get("title", ""))[0] or domain_of(url)
            leads.append(Lead(id=make_id(name, url, q.location), company_name=name,
                              website_url=url, summary=item.get("content", "")[:500]))
        return leads

    def enrich(self, lead: Lead) -> tuple[Lead, list[str]]:
        """Adds website text + email (Firecrawl) and company facts (Apollo)."""
        logs: list[str] = []
        if not lead.website_url or domain_of(lead.website_url).endswith("example.com"):
            return lead, logs
        summary, email = lead.summary, lead.email
        try:
            from firecrawl import Firecrawl

            doc = Firecrawl(api_key=os.environ["FIRECRAWL_API_KEY"], max_retries=1).scrape(
                lead.website_url, formats=["markdown"], only_main_content=False, timeout=30000)
            text = doc.markdown or ""
            email = email or next(
                (m for m in EMAIL_RE.findall(text) if self.validate_email(m)), None)
            summary = f"{summary}\nWebsite: {text[:2500]}"
        except Exception as e:
            logs.append(f"Firecrawl skipped for {lead.company_name}: {type(e).__name__}")
        try:
            r = requests.get("https://api.apollo.io/api/v1/organizations/enrich",
                             headers={"x-api-key": os.environ["APOLLO_API_KEY"]},
                             params={"domain": domain_of(lead.website_url)}, timeout=15)
            r.raise_for_status()
            org = r.json().get("organization") or {}
            facts = {k: org.get(k) for k in ("industry", "estimated_num_employees",
                                             "short_description") if org.get(k)}
            if facts:
                summary = f"{summary}\nApollo: {json.dumps(facts)[:600]}"
        except Exception as e:
            logs.append(f"Apollo skipped for {lead.company_name}: {type(e).__name__}")
        return lead.model_copy(update={"summary": summary, "email": email}), logs

    def load_demo_fallback(self) -> list[Lead]:
        rows = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
        return [Lead(id=make_id(r["company_name"], r["website_url"], "demo"), **r) for r in rows]

    def validate_email(self, email: str) -> bool:
        return bool(EMAIL_RE.fullmatch(email)) and not email.lower().endswith(ASSET_ENDINGS)

    def deduplicate(self, leads: list[Lead]) -> list[Lead]:
        return list({lead.id: lead for lead in reversed(leads)}.values())[::-1]
