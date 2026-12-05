from __future__ import annotations

import base64
import hashlib
import os
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import auth, db, gemini
from app.models import (
    CreateFriendRequest,
    CreateTextNoteRequest,
    CreateTextPastGiftRequest,
    FriendDetail,
    FriendSummary,
    GoogleAuthRequest,
    NoteItem,
    PastGiftItem,
    RecommendationResponse,
    RecommendRequest,
    UpdateNoteRequest,
    UpdatePastGiftRequest,
    UserInfo,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

load_dotenv(BASE_DIR / ".env", override=False)

MAX_AUDIO_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_IMAGE_BYTES = 10 * 1024 * 1024  # 10 MB

app = FastAPI(title="JustGiftLah", version="1.0.0")


@app.on_event("startup")
def _startup() -> None:
    db.init_db()


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/config")
def get_config() -> dict:
    return {
        "googleClientId": auth.get_google_client_id(),
        "devBypassEnabled": auth.is_dev_bypass_enabled(),
        "devReloadEnabled": os.getenv("DEV_RELOAD", "false").strip().lower() == "true",
        "geminiConfigured": gemini.is_gemini_configured(),
        "geminiModel": gemini.get_gemini_model(),
    }


@app.get("/api/dev/reload-version")
def get_dev_reload_version(response: Response) -> dict[str, str]:
    if os.getenv("DEV_RELOAD", "false").strip().lower() != "true":
        raise HTTPException(status_code=404, detail="Not found")

    digest = hashlib.sha256()
    for root in (BASE_DIR / "app", STATIC_DIR):
        for path in sorted(root.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            stat = path.stat()
            digest.update(str(path.relative_to(BASE_DIR)).encode())
            digest.update(f"{stat.st_mtime_ns}:{stat.st_size}".encode())

    response.headers["Cache-Control"] = "no-store"
    return {"version": digest.hexdigest()}


# --- Authentication ---

@app.post("/api/auth/google", response_model=UserInfo)
def login_google(
    body: GoogleAuthRequest, request: Request, response: Response
) -> UserInfo:
    user = auth.verify_google_credential(body.credential)
    db.ensure_user_seeded(user.email)
    auth.set_session_cookie(response, user, request)
    return user


@app.post("/api/auth/dev-login", response_model=UserInfo)
def dev_login(request: Request, response: Response) -> UserInfo:
    if not auth.is_dev_bypass_enabled():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dev bypass login is disabled.",
        )
    user = UserInfo(
        email="demo@giftcue.local",
        name="Local Demo User",
        picture=None,
        isDevBypass=True,
    )
    db.ensure_user_seeded(user.email)
    auth.set_session_cookie(response, user, request)
    return user


@app.get("/api/auth/me", response_model=UserInfo)
def get_me(user: UserInfo = Depends(auth.get_current_user)) -> UserInfo:
    return user


@app.post("/api/auth/logout")
def logout(response: Response) -> dict[str, bool]:
    auth.clear_session_cookie(response)
    return {"ok": True}


# --- Friends & Demo Reset ---

@app.get("/api/friends", response_model=list[FriendSummary])
def list_friends(user: UserInfo = Depends(auth.get_current_user)) -> list[FriendSummary]:
    return db.list_friends(user.email)


@app.post("/api/friends", response_model=FriendSummary, status_code=status.HTTP_201_CREATED)
def create_friend(
    body: CreateFriendRequest, user: UserInfo = Depends(auth.get_current_user)
) -> FriendSummary:
    return db.create_friend(user.email, body.name, body.relationship, body.upcomingOccasion)


@app.get("/api/friends/{friend_id}", response_model=FriendDetail)
def get_friend(
    friend_id: int, user: UserInfo = Depends(auth.get_current_user)
) -> FriendDetail:
    friend = db.get_friend_detail(user.email, friend_id)
    if not friend:
        raise HTTPException(status_code=404, detail="Friend not found")
    return friend


@app.post("/api/demo/reset", response_model=list[FriendSummary])
def reset_demo(user: UserInfo = Depends(auth.get_current_user)) -> list[FriendSummary]:
    db.reset_demo_data(user.email)
    return db.list_friends(user.email)


# --- Helper for Media Validation ---

async def _read_upload(
    file: UploadFile, allowed_prefix: str, max_bytes: int, fallback_mime: str
) -> tuple[bytes, str]:
    mime = (file.content_type or fallback_mime).split(";")[0].strip().lower()
    if not mime.startswith(allowed_prefix):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Expected {allowed_prefix}* file, got '{mime}'.",
        )
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File too large (max {max_bytes // (1024 * 1024)} MB).",
        )
    return data, mime


def _make_image_preview(data: bytes, mime: str) -> Optional[str]:
    # Only embed inline data URL for reasonably small images so SQLite stays nimble
    if len(data) <= 450 * 1024:
        b64 = base64.b64encode(data).decode("ascii")
        return f"data:{mime};base64,{b64}"
    return None


# --- Notes Endpoints (Text, Audio, Image) ---

@app.post("/api/friends/{friend_id}/notes/text", response_model=NoteItem, status_code=201)
def create_text_note(
    friend_id: int,
    body: CreateTextNoteRequest,
    user: UserInfo = Depends(auth.get_current_user),
) -> NoteItem:
    friend = db.get_friend_detail(user.email, friend_id)
    if not friend:
        raise HTTPException(status_code=404, detail="Friend not found")

    if gemini.is_gemini_configured():
        extracted = gemini.extract_note_from_text(friend.name, body.content)
        content, summary, clues = extracted.content, extracted.summary, extracted.clues
    else:
        content = body.content.strip()
        summary = content[:140]
        clues = []

    note = db.add_note(
        owner_email=user.email,
        friend_id=friend_id,
        source_mode="text",
        content=content,
        summary=summary,
        clues=clues,
        created_at=body.createdAt,
    )
    assert note is not None
    return note


@app.post("/api/friends/{friend_id}/notes/audio", response_model=NoteItem, status_code=201)
async def create_audio_note(
    friend_id: int,
    audio: UploadFile = File(...),
    user: UserInfo = Depends(auth.get_current_user),
) -> NoteItem:
    friend = db.get_friend_detail(user.email, friend_id)
    if not friend:
        raise HTTPException(status_code=404, detail="Friend not found")

    data, mime = await _read_upload(audio, "audio/", MAX_AUDIO_BYTES, "audio/webm")
    extracted = gemini.extract_note_from_audio(friend.name, data, mime)

    note = db.add_note(
        owner_email=user.email,
        friend_id=friend_id,
        source_mode="audio",
        content=extracted.content,
        summary=extracted.summary,
        clues=extracted.clues,
    )
    assert note is not None
    return note


@app.post("/api/friends/{friend_id}/notes/image", response_model=NoteItem, status_code=201)
async def create_image_note(
    friend_id: int,
    image: UploadFile = File(...),
    caption: str = Form(default=""),
    user: UserInfo = Depends(auth.get_current_user),
) -> NoteItem:
    friend = db.get_friend_detail(user.email, friend_id)
    if not friend:
        raise HTTPException(status_code=404, detail="Friend not found")

    data, mime = await _read_upload(image, "image/", MAX_IMAGE_BYTES, "image/jpeg")
    extracted = gemini.extract_note_from_image(friend.name, data, mime, caption)
    preview = _make_image_preview(data, mime)

    note = db.add_note(
        owner_email=user.email,
        friend_id=friend_id,
        source_mode="image",
        content=extracted.content,
        summary=extracted.summary,
        clues=extracted.clues,
        media_preview=preview,
    )
    assert note is not None
    return note


@app.patch("/api/friends/{friend_id}/notes/{note_id}", response_model=NoteItem)
def update_note(
    friend_id: int,
    note_id: int,
    body: UpdateNoteRequest,
    user: UserInfo = Depends(auth.get_current_user),
) -> NoteItem:
    updated = db.update_note(user.email, friend_id, note_id, body.content, body.summary)
    if not updated:
        raise HTTPException(status_code=404, detail="Note not found")
    return updated


@app.delete("/api/friends/{friend_id}/notes/{note_id}")
def delete_note(
    friend_id: int, note_id: int, user: UserInfo = Depends(auth.get_current_user)
) -> dict[str, bool]:
    deleted = db.delete_note(user.email, friend_id, note_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Note not found")
    return {"ok": True}


# --- Past Gifts Endpoints (Text, Audio, Image) ---

@app.post(
    "/api/friends/{friend_id}/past-gifts/text",
    response_model=PastGiftItem,
    status_code=201,
)
def create_text_past_gift(
    friend_id: int,
    body: CreateTextPastGiftRequest,
    user: UserInfo = Depends(auth.get_current_user),
) -> PastGiftItem:
    gift = db.add_past_gift(
        owner_email=user.email,
        friend_id=friend_id,
        source_mode="text",
        item=body.item,
        reaction=body.reaction,
        sentiment=body.sentiment,
        cost=body.cost,
        created_at=body.createdAt,
    )
    if not gift:
        raise HTTPException(status_code=404, detail="Friend not found")
    return gift


@app.post(
    "/api/friends/{friend_id}/past-gifts/audio",
    response_model=PastGiftItem,
    status_code=201,
)
async def create_audio_past_gift(
    friend_id: int,
    audio: UploadFile = File(...),
    user: UserInfo = Depends(auth.get_current_user),
) -> PastGiftItem:
    friend = db.get_friend_detail(user.email, friend_id)
    if not friend:
        raise HTTPException(status_code=404, detail="Friend not found")

    data, mime = await _read_upload(audio, "audio/", MAX_AUDIO_BYTES, "audio/webm")
    extracted = gemini.extract_past_gift_from_audio(friend.name, data, mime)

    gift = db.add_past_gift(
        owner_email=user.email,
        friend_id=friend_id,
        source_mode="audio",
        item=extracted.item,
        reaction=extracted.reaction,
        sentiment=extracted.sentiment,
        cost=extracted.cost,
    )
    assert gift is not None
    return gift


@app.post(
    "/api/friends/{friend_id}/past-gifts/image",
    response_model=PastGiftItem,
    status_code=201,
)
async def create_image_past_gift(
    friend_id: int,
    image: UploadFile = File(...),
    caption: str = Form(default=""),
    user: UserInfo = Depends(auth.get_current_user),
) -> PastGiftItem:
    friend = db.get_friend_detail(user.email, friend_id)
    if not friend:
        raise HTTPException(status_code=404, detail="Friend not found")

    data, mime = await _read_upload(image, "image/", MAX_IMAGE_BYTES, "image/jpeg")
    extracted = gemini.extract_past_gift_from_image(friend.name, data, mime, caption)
    preview = _make_image_preview(data, mime)

    gift = db.add_past_gift(
        owner_email=user.email,
        friend_id=friend_id,
        source_mode="image",
        item=extracted.item,
        reaction=extracted.reaction,
        sentiment=extracted.sentiment,
        cost=extracted.cost,
        media_preview=preview,
    )
    assert gift is not None
    return gift


@app.patch(
    "/api/friends/{friend_id}/past-gifts/{gift_id}",
    response_model=PastGiftItem,
)
def update_past_gift(
    friend_id: int,
    gift_id: int,
    body: UpdatePastGiftRequest,
    user: UserInfo = Depends(auth.get_current_user),
) -> PastGiftItem:
    updated = db.update_past_gift(
        user.email,
        friend_id,
        gift_id,
        body.item,
        body.reaction,
        body.sentiment,
        body.cost,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Past gift not found")
    return updated


@app.delete("/api/friends/{friend_id}/past-gifts/{gift_id}")
def delete_past_gift(
    friend_id: int, gift_id: int, user: UserInfo = Depends(auth.get_current_user)
) -> dict[str, bool]:
    deleted = db.delete_past_gift(user.email, friend_id, gift_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Past gift not found")
    return {"ok": True}


# --- Citation-Grounded Recommendations ---

@app.post(
    "/api/friends/{friend_id}/recommend",
    response_model=RecommendationResponse,
)
def recommend_gifts(
    friend_id: int,
    body: RecommendRequest,
    user: UserInfo = Depends(auth.get_current_user),
) -> RecommendationResponse:
    friend = db.get_friend_detail(user.email, friend_id)
    if not friend:
        raise HTTPException(status_code=404, detail="Friend not found")
    return gemini.generate_recommendations(friend, body)
