from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class MoneyItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    amount: Optional[str] = None
    currency: Optional[str] = None
    description: Optional[str] = None


class ActionItem(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str
    due_date: Optional[str] = Field(
        None, description="ISO-8601 date if known, else best-effort text"
    )
    priority: str = Field("medium", description="low | medium | high")


class MailExtraction(BaseModel):
    model_config = ConfigDict(extra="ignore")

    sender: Optional[str] = None
    document_type: Optional[str] = None
    subject_or_reference: Optional[str] = None
    summary: str = ""
    amounts: List[MoneyItem] = Field(default_factory=list)
    due_dates: List[str] = Field(default_factory=list)
    urgency: str = Field("medium", description="low | medium | high | critical")
    action_items: List[ActionItem] = Field(default_factory=list)
    reminders_suggested: List[str] = Field(
        default_factory=list,
        description="Human-readable reminder suggestions, e.g. Pay by X",
    )
    red_flags: List[str] = Field(
        default_factory=list,
        description="Missing info, ambiguous dates, legal exposure hints",
    )
