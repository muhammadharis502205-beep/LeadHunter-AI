"""Pydantic schemas (Class Diagram)."""
import operator
from datetime import datetime, timezone
from enum import Enum
from typing import Annotated, Optional

from pydantic import BaseModel, Field


def now() -> datetime:
    return datetime.now(timezone.utc)


class LeadStatus(str, Enum):
    NEW = "NEW"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    REJECTED_LOW_SCORE = "REJECTED_LOW_SCORE"


class SearchQuery(BaseModel):
    niche: str = Field(min_length=2)
    location: str = Field(min_length=2)
    limit: int = Field(default=5, ge=1, le=20)
    user_offer: str = Field(min_length=5)
    tone: str = "Professional"


class Lead(BaseModel):
    id: str
    company_name: str
    website_url: str = ""
    email: Optional[str] = None
    phone: Optional[str] = None
    summary: str = ""
    score: Optional[int] = None
    score_reason: Optional[str] = None
    status: LeadStatus = LeadStatus.NEW
    created_at: datetime = Field(default_factory=now)


class OutreachDraft(BaseModel):
    id: str
    lead_id: str
    subject: str
    body: str
    linkedin_dm: str
    is_edited: bool = False
    updated_at: datetime = Field(default_factory=now)


class EmailDraft(BaseModel):
    """An email the user saved to the draft list (one per lead)."""
    lead_id: str
    company_name: str
    to_email: str
    subject: str
    body: str
    updated_at: datetime = Field(default_factory=now)


class PipelineState(BaseModel):
    """LangGraph state. Fields with operator.add are appended, not replaced."""
    query: SearchQuery
    raw_leads: list[Lead] = []
    index: int = 0
    qualified_leads: Annotated[list[Lead], operator.add] = []
    drafts: Annotated[list[OutreachDraft], operator.add] = []
    logs: Annotated[list[str], operator.add] = []
    used_fallback: bool = False
