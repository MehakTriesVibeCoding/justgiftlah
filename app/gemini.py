from __future__ import annotations

import os
from datetime import datetime
from typing import Optional

from fastapi import HTTPException, status
from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.models import (
    FriendDetail,
    GeminiRecommendationPayload,
    GroundingSource,
    NoteExtraction,
    NoteItem,
    PastGiftExtraction,
    PastGiftItem,
    RecommendationResponse,
    RecommendRequest,
    VerifiedGiftIdea,
)


def get_gemini_model() -> str:
    return os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip() or "gemini-3.5-flash-lite"


def is_gemini_configured() -> bool:
    return bool(os.getenv("GEMINI_API_KEY", "").strip())


def _get_client() -> genai.Client:
    if os.getenv("DEV_BYPASS_AUTH", "false").strip().lower() == "true":
        from pathlib import Path
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

    api_key = os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'")
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GEMINI_API_KEY is not configured on the server.",
        )
    use_vertex = (
        os.getenv("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() == "true"
        or api_key.startswith("AQ.")
    )
    if use_vertex:
        return genai.Client(vertexai=True, api_key=api_key)
    return genai.Client(api_key=api_key)


def _short_date(iso_ts: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return dt.strftime("%b %d, %Y")
    except Exception:
        return iso_ts[:10]


def _call_gemini(contents, schema, temperature: float = 0.2, use_search: bool = False):
    client = _get_client()
    config_kwargs = {
        "response_mime_type": "application/json",
        "response_schema": schema,
        "temperature": temperature,
    }
    if use_search:
        config_kwargs["tools"] = [types.Tool(google_search=types.GoogleSearch())]
    try:
        return client.models.generate_content(
            model=get_gemini_model(),
            contents=contents,
            config=types.GenerateContentConfig(**config_kwargs),
        )
    except genai_errors.APIError as exc:
        # If the model rejects combining google_search + response_schema, fall back cleanly
        if use_search and exc.code == 400:
            config_kwargs.pop("tools", None)
            try:
                return client.models.generate_content(
                    model=get_gemini_model(),
                    contents=contents,
                    config=types.GenerateContentConfig(**config_kwargs),
                )
            except genai_errors.APIError as exc2:
                code = exc2.code if isinstance(exc2.code, int) and 400 <= exc2.code < 600 else 502
                raise HTTPException(
                    status_code=code,
                    detail=f"Gemini API error ({exc2.code}): {exc2.message}",
                ) from exc2
        code = exc.code if isinstance(exc.code, int) and 400 <= exc.code < 600 else 502
        raise HTTPException(
            status_code=code,
            detail=f"Gemini API error ({exc.code}): {exc.message}",
        ) from exc


def _extract_grounding_sources(resp) -> list[GroundingSource]:
    sources: list[GroundingSource] = []
    seen: set[str] = set()
    try:
        candidates = getattr(resp, "candidates", None) or []
        if not candidates:
            return sources
        meta = getattr(candidates[0], "grounding_metadata", None)
        chunks = getattr(meta, "grounding_chunks", None) or []
        for chunk in chunks:
            web = getattr(chunk, "web", None)
            uri = getattr(web, "uri", None) if web else None
            title = getattr(web, "title", None) if web else None
            if uri and uri.startswith(("http://", "https://")) and uri not in seen:
                seen.add(uri)
                sources.append(GroundingSource(title=title or uri, url=uri))
    except Exception:
        pass
    return sources


def extract_note_from_text(friend_name: str, raw_text: str) -> NoteExtraction:
    prompt = (
        f"You are extracting gift-relevant clues about a friend named {friend_name} "
        "from a short note. Keep the original meaning intact, write a concise 1-sentence summary, "
        "and extract up to 5 concrete clues (interest, dislike, brand, wishlist, lifestyle, occasion, constraint). "
        "Do not invent facts not present in the note.\n\n"
        f"NOTE:\n{raw_text}"
    )
    resp = _call_gemini(prompt, NoteExtraction, temperature=0.2)
    parsed = NoteExtraction.model_validate_json(resp.text)
    if not parsed.content.strip():
        parsed.content = raw_text.strip()
    return parsed


def extract_note_from_audio(
    friend_name: str, audio_bytes: bytes, mime_type: str
) -> NoteExtraction:
    prompt = (
        f"Listen to this voice memo about a friend named {friend_name}. "
        "1) Produce a clean, accurate transcript in `content`. "
        "2) Write a concise 1-sentence takeaway in `summary`. "
        "3) Extract up to 5 concrete gift-relevant clues (interests, dislikes, wishlists, brands, constraints) in `clues`. "
        "Only report what is actually spoken; never hallucinate details."
    )
    resp = _call_gemini(
        [types.Part.from_bytes(data=audio_bytes, mime_type=mime_type), prompt],
        NoteExtraction,
        temperature=0.2,
    )
    return NoteExtraction.model_validate_json(resp.text)


def extract_note_from_image(
    friend_name: str,
    image_bytes: bytes,
    mime_type: str,
    caption: str = "",
) -> NoteExtraction:
    caption_line = f"\nUser caption: {caption.strip()}" if caption.strip() else ""
    prompt = (
        f"Inspect this image (it may be a chat screenshot like WhatsApp/Telegram or a photo of an item) "
        f"logged about a friend named {friend_name}.{caption_line}\n"
        "1) In `content`, describe the key message or item shown (quote key phrases if it's a chat screenshot). "
        "2) In `summary`, write a 1-sentence gift-relevant takeaway. "
        "3) In `clues`, extract up to 5 concrete preference clues (interests, dislikes, brands, styles, constraints). "
        "Only use what is visible in the image and caption."
    )
    resp = _call_gemini(
        [types.Part.from_bytes(data=image_bytes, mime_type=mime_type), prompt],
        NoteExtraction,
        temperature=0.2,
    )
    return NoteExtraction.model_validate_json(resp.text)


def extract_past_gift_from_audio(
    friend_name: str, audio_bytes: bytes, mime_type: str
) -> PastGiftExtraction:
    prompt = (
        f"Listen to this voice memo describing a past gift given to {friend_name} and their reaction. "
        "Extract the gifted `item`, a clear `reaction` explaining how they reacted and why, "
        "their `sentiment` (loved, liked, meh, or disliked), and numeric `cost` if mentioned (else null). "
        "Only report what is actually spoken."
    )
    resp = _call_gemini(
        [types.Part.from_bytes(data=audio_bytes, mime_type=mime_type), prompt],
        PastGiftExtraction,
        temperature=0.2,
    )
    return PastGiftExtraction.model_validate_json(resp.text)


def extract_past_gift_from_image(
    friend_name: str,
    image_bytes: bytes,
    mime_type: str,
    caption: str = "",
) -> PastGiftExtraction:
    caption_line = f"\nUser caption: {caption.strip()}" if caption.strip() else ""
    prompt = (
        f"Inspect this screenshot or photo showing a past gift given to {friend_name} and/or their reaction to it.{caption_line}\n"
        "Extract the gifted `item`, a clear `reaction` summarizing how they responded and why, "
        "their `sentiment` (loved, liked, meh, or disliked), and numeric `cost` if visible (else null). "
        "Only rely on what is visible in the image and caption."
    )
    resp = _call_gemini(
        [types.Part.from_bytes(data=image_bytes, mime_type=mime_type), prompt],
        PastGiftExtraction,
        temperature=0.2,
    )
    return PastGiftExtraction.model_validate_json(resp.text)


def _format_context(notes: list[NoteItem], past_gifts: list[PastGiftItem]) -> str:
    lines: list[str] = ["NOTES (chronological):"]
    if not notes:
        lines.append("  (No notes provided)")
    else:
        for n in notes:
            clue_str = ", ".join(f"{c.category}: {c.detail}" for c in n.clues)
            lines.append(
                f"- [{n.refId} | {_short_date(n.createdAt)} | {n.sourceMode}]: {n.content}"
            )
            if clue_str:
                lines.append(f"    Clues: {clue_str}")

    lines.append("\nPAST GIFTS & REACTIONS (chronological):")
    if not past_gifts:
        lines.append("  (No past gifts logged yet)")
    else:
        for g in past_gifts:
            cost_str = f" | Cost: {g.cost:g}" if g.cost is not None else ""
            lines.append(
                f"- [{g.refId} | {_short_date(g.createdAt)} | {g.sourceMode} | sentiment={g.sentiment}{cost_str}]: "
                f'Item: "{g.item}" | Reaction: "{g.reaction}"'
            )
    return "\n".join(lines)


def generate_recommendations(
    friend: FriendDetail,
    req: RecommendRequest,
) -> RecommendationResponse:
    # Filter notes & past gifts if the caller specified an explicit subset (Before vs After mode)
    if req.noteRefIds is not None:
        wanted_notes = set(req.noteRefIds)
        selected_notes = [n for n in friend.notes if n.refId in wanted_notes]
    else:
        selected_notes = list(friend.notes)

    if req.pastGiftRefIds is not None:
        wanted_gifts = set(req.pastGiftRefIds)
        selected_gifts = [g for g in friend.pastGifts if g.refId in wanted_gifts]
    else:
        selected_gifts = list(friend.pastGifts)

    if not selected_notes and not selected_gifts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Add or select at least one note or past gift before generating recommendations.",
        )

    valid_refs = {n.refId for n in selected_notes} | {g.refId for g in selected_gifts}
    context_block = _format_context(selected_notes, selected_gifts)
    extra_line = (
        f"- Extra constraints: {req.extraConstraints.strip()}\n"
        if req.extraConstraints.strip()
        else ""
    )

    prompt = (
        f"You are JustGiftLah, a grounded personal gift-reasoning engine helping the user pick a gift for {friend.name} ({friend.relationship}).\n\n"
        "HARD RULES (ANTI-HALLUCINATION & CONSTRAINTS):\n"
        "1. Synthesize the ENTIRE provided history (all notes AND all past gift reactions), NOT just the latest note.\n"
        "2. Every recommendation MUST explicitly reference specific IDs from the provided context in BOTH `reasoning` (e.g. 'because she mentioned wanting to learn pottery in [N2] and disliked the practical toaster [G1]') AND `sourceNoteRefs` (e.g. ['N2', 'G1']).\n"
        f"3. ONLY cite IDs from this exact allowed list: {sorted(valid_refs)}. Never invent or cite any ID not in this list.\n"
        "4. Respect negative past gift reactions (sentiment='disliked' or 'meh') as hard anti-patterns — explain how each idea avoids them.\n"
        f"5. HARD BUDGET CONSTRAINT: Every idea's `estCost` MUST be <= {req.maxBudget:g} {req.currency}. Exclude anything over budget.\n"
        f"6. HARD TIME-TO-BUY CONSTRAINT: Every idea MUST realistically be obtainable within '{req.timeToBuy}' in {req.region}.\n"
        "7. If a great idea is borderline on budget or timing, set `fitsConstraints` to false and explain clearly in `constraintNote`.\n"
        "8. USE GOOGLE SEARCH to find REAL buyable products, workshops, or stores in the requested region. Put the real product/store HTTPS URL in `buyUrl`, ground `estCost` directly from that page's listed price, and explain the price source in `priceSourceNote` (e.g. 'Listed at SGD 68 on <store>'). Never invent fake URLs.\n\n"
        "USER CONSTRAINTS:\n"
        f"- Max budget: {req.currency} {req.maxBudget:g}\n"
        f"- Region: {req.region}\n"
        f"- Time to buy: {req.timeToBuy}\n"
        f"- Occasion: {req.occasion}\n"
        f"{extra_line}\n"
        f"{context_block}\n"
    )

    model_name = get_gemini_model()
    resp = _call_gemini(prompt, GeminiRecommendationPayload, temperature=0.3, use_search=True)
    payload = GeminiRecommendationPayload.model_validate_json(resp.text)
    grounding_sources = _extract_grounding_sources(resp)

    # Programmatic anti-hallucination & hard-budget verification
    verified_items: list[VerifiedGiftIdea] = []
    for item in payload.recommendations:
        verified_refs = [r for r in item.sourceNoteRefs if r in valid_refs]
        dropped_refs = [r for r in item.sourceNoteRefs if r not in valid_refs]
        budget_ok = item.estCost <= req.maxBudget
        fits = item.fitsConstraints and budget_ok
        constraint_note = item.constraintNote
        if not budget_ok:
            constraint_note = (
                f"Flagged by verifier: estCost ({item.currency} {item.estCost:g}) exceeds "
                f"budget ({req.currency} {req.maxBudget:g}). {constraint_note}"
            )
        clean_url = item.buyUrl.strip() if item.buyUrl else ""
        if clean_url and not clean_url.startswith(("http://", "https://")):
            clean_url = ""
        verified_items.append(
            VerifiedGiftIdea(
                **item.model_dump(exclude={"fitsConstraints", "constraintNote", "sourceNoteRefs", "buyUrl"}),
                sourceNoteRefs=verified_refs,
                fitsConstraints=fits,
                constraintNote=constraint_note,
                buyUrl=clean_url,
                verifiedRefs=verified_refs,
                droppedInvalidRefs=dropped_refs,
                budgetVerified=budget_ok,
            )
        )

    capabilities = ["Structured JSON Output", "Citation-Verified Reasoning"]
    if grounding_sources or any(i.buyUrl for i in verified_items):
        capabilities.append("Google Search Grounding")
    modes_present = {n.sourceMode for n in selected_notes} | {
        g.sourceMode for g in selected_gifts
    }
    if "audio" in modes_present:
        capabilities.append("Multimodal Audio Memory")
    if "image" in modes_present:
        capabilities.append("Multimodal Vision Memory")

    context_label = (
        f"{len(selected_notes)} note{'s' if len(selected_notes) != 1 else ''}"
        f" + {len(selected_gifts)} past gift reaction{'s' if len(selected_gifts) != 1 else ''}"
    )

    return RecommendationResponse(
        tasteProfileSummary=payload.tasteProfileSummary,
        avoidPatterns=payload.avoidPatterns,
        contextLabel=context_label,
        usedNoteRefs=[n.refId for n in selected_notes],
        usedGiftRefs=[g.refId for g in selected_gifts],
        geminiModel=model_name,
        geminiCapabilitiesUsed=capabilities,
        groundingSources=grounding_sources,
        recommendations=verified_items,
    )
