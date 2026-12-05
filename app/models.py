from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field


SourceMode = Literal["text", "audio", "image"]
Sentiment = Literal["loved", "liked", "meh", "disliked"]
ClueCategory = Literal[
    "interest",
    "dislike",
    "brand",
    "wishlist",
    "lifestyle",
    "occasion",
    "constraint",
]


class Clue(BaseModel):
    category: ClueCategory = Field(description="Type of preference clue extracted from the note")
    detail: str = Field(description="Short, specific preference or fact (3-10 words)")


# --- Gemini Structured Output Schemas ---

class NoteExtraction(BaseModel):
    content: str = Field(
        description="Clean transcript of the voice memo, concise transcription/description of the chat screenshot or photo, or cleaned text note"
    )
    summary: str = Field(description="One-sentence distilled takeaway for fast scanning and low-token prompting")
    clues: list[Clue] = Field(
        default_factory=list,
        description="Up to 5 concise preference clues extracted from this memory",
    )


class PastGiftExtraction(BaseModel):
    item: str = Field(description="Name of the past gift that was given")
    reaction: str = Field(
        description="Clear summary of how the friend reacted and WHY they loved or disliked it"
    )
    sentiment: Sentiment = Field(description="Overall reaction sentiment: loved, liked, meh, or disliked")
    cost: Optional[float] = Field(default=None, description="Approximate gift cost if mentioned, else null")


class GroundingSource(BaseModel):
    title: str
    url: str


class GeminiGiftIdea(BaseModel):
    idea: str = Field(description="Specific, concrete, buyable gift idea")
    estCost: float = Field(description="Estimated numeric cost in the requested currency, grounded from the linked product/store page")
    currency: str = Field(description="3-letter currency code, e.g. SGD, USD")
    estTimeToGet: str = Field(
        description="Realistic time to purchase/receive in the requested region, e.g. 'Instant e-voucher (today)' or '2-3 days via Amazon SG'"
    )
    fitsConstraints: bool = Field(
        description="True only if estCost <= maxBudget AND estTimeToGet fits within the user's time-to-buy deadline"
    )
    constraintNote: str = Field(
        description="Short explanation of how this fits (or flags any tight constraint) for budget and time-to-buy"
    )
    reasoning: str = Field(
        description="Explicitly reference specific note IDs and past gift IDs (e.g. [N2], [G1]) explaining why this fits and how it respects past reactions"
    )
    sourceNoteRefs: list[str] = Field(
        description="Exact list of referenced IDs from the provided context only, e.g. ['N2', 'N3', 'G1']"
    )
    whereToBuy: str = Field(
        description="Actionable store, studio, or online platform name localized to the user's region"
    )
    buyUrl: str = Field(
        default="",
        description="Direct HTTPS URL from Google Search where this exact item/workshop can be purchased and its price verified",
    )
    priceSourceNote: str = Field(
        default="",
        description="Short note stating where the price came from (e.g. 'Listed at SGD 65 on Goodman Ceramic Studio website')",
    )
    personalizationTip: str = Field(
        description="Concrete tip on how to present it or what to write on the card"
    )


class GeminiRecommendationPayload(BaseModel):
    tasteProfileSummary: str = Field(
        description="2-sentence synthesis of what makes this friend tick based ONLY on the provided notes and past gift reactions"
    )
    avoidPatterns: list[str] = Field(
        default_factory=list,
        description="Explicit anti-patterns learned from disliked/meh past gifts or dislike clues",
    )
    recommendations: list[GeminiGiftIdea] = Field(
        description="3 to 4 ranked gift ideas strictly grounded in the provided notes and past gifts"
    )


# --- API Request / Response Models ---

class UserInfo(BaseModel):
    email: str
    name: str
    picture: Optional[str] = None
    isDevBypass: bool = False


class GoogleAuthRequest(BaseModel):
    credential: str


class CreateFriendRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    relationship: str = Field(default="Friend", max_length=60)
    upcomingOccasion: str = Field(default="Birthday", max_length=80)


class NoteItem(BaseModel):
    id: int
    friendId: int
    refId: str
    createdAt: str
    sourceMode: SourceMode
    content: str
    summary: str
    clues: list[Clue] = Field(default_factory=list)
    mediaPreview: Optional[str] = None


class PastGiftItem(BaseModel):
    id: int
    friendId: int
    refId: str
    createdAt: str
    sourceMode: SourceMode
    item: str
    reaction: str
    sentiment: Sentiment
    cost: Optional[float] = None
    mediaPreview: Optional[str] = None


class FriendSummary(BaseModel):
    id: int
    name: str
    relationship: str
    upcomingOccasion: str
    noteCount: int
    pastGiftCount: int


class FriendDetail(BaseModel):
    id: int
    name: str
    relationship: str
    upcomingOccasion: str
    notes: list[NoteItem]
    pastGifts: list[PastGiftItem]


class CreateTextNoteRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    createdAt: Optional[str] = None


class UpdateNoteRequest(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    summary: Optional[str] = Field(default=None, max_length=500)


class CreateTextPastGiftRequest(BaseModel):
    item: str = Field(min_length=1, max_length=200)
    reaction: str = Field(min_length=1, max_length=2000)
    sentiment: Sentiment = "loved"
    cost: Optional[float] = None
    createdAt: Optional[str] = None


class UpdatePastGiftRequest(BaseModel):
    item: str = Field(min_length=1, max_length=200)
    reaction: str = Field(min_length=1, max_length=2000)
    sentiment: Sentiment = "loved"
    cost: Optional[float] = None


class RecommendRequest(BaseModel):
    maxBudget: float = Field(gt=0, le=50000, default=80)
    currency: str = Field(default="SGD", max_length=10)
    region: str = Field(default="Singapore", max_length=60)
    timeToBuy: str = Field(default="Today (same-day / in-store / e-voucher)", max_length=100)
    occasion: str = Field(default="Birthday", max_length=80)
    extraConstraints: str = Field(default="", max_length=400)
    noteRefIds: Optional[list[str]] = Field(
        default=None,
        description="Optional subset of note ref IDs (e.g. ['N1']) for Before/After comparison; None = all notes",
    )
    pastGiftRefIds: Optional[list[str]] = Field(
        default=None,
        description="Optional subset of past gift ref IDs (e.g. []) for Before/After comparison; None = all past gifts",
    )


class VerifiedGiftIdea(GeminiGiftIdea):
    verifiedRefs: list[str] = Field(default_factory=list)
    droppedInvalidRefs: list[str] = Field(default_factory=list)
    budgetVerified: bool = True


class RecommendationResponse(BaseModel):
    tasteProfileSummary: str
    avoidPatterns: list[str]
    contextLabel: str
    usedNoteRefs: list[str]
    usedGiftRefs: list[str]
    geminiModel: str
    geminiCapabilitiesUsed: list[str]
    groundingSources: list[GroundingSource] = Field(default_factory=list)
    recommendations: list[VerifiedGiftIdea]
