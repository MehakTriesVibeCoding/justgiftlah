from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Iterator, Optional

from app.models import (
    Clue,
    FriendDetail,
    FriendSummary,
    NoteItem,
    PastGiftItem,
    Sentiment,
    SourceMode,
)


def get_db_path() -> str:
    return os.getenv("DB_PATH", "/tmp/giftcue.db")


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(get_db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS friends (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_email TEXT NOT NULL,
                name TEXT NOT NULL,
                relationship TEXT NOT NULL DEFAULT 'Friend',
                upcoming_occasion TEXT NOT NULL DEFAULT 'Birthday',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                friend_id INTEGER NOT NULL,
                ref_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                source_mode TEXT NOT NULL,
                content TEXT NOT NULL,
                summary TEXT NOT NULL,
                clues_json TEXT NOT NULL DEFAULT '[]',
                media_preview TEXT,
                FOREIGN KEY (friend_id) REFERENCES friends(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS past_gifts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                friend_id INTEGER NOT NULL,
                ref_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                source_mode TEXT NOT NULL,
                item TEXT NOT NULL,
                reaction TEXT NOT NULL,
                sentiment TEXT NOT NULL,
                cost REAL,
                media_preview TEXT,
                FOREIGN KEY (friend_id) REFERENCES friends(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_friends_owner ON friends(owner_email);
            CREATE INDEX IF NOT EXISTS idx_notes_friend ON notes(friend_id);
            CREATE INDEX IF NOT EXISTS idx_gifts_friend ON past_gifts(friend_id);
            """
        )


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _next_ref_id(conn: sqlite3.Connection, table: str, prefix: str, friend_id: int) -> str:
    rows = conn.execute(
        f"SELECT ref_id FROM {table} WHERE friend_id = ?", (friend_id,)
    ).fetchall()
    max_num = 0
    for row in rows:
        ref = row["ref_id"]
        if ref.startswith(prefix) and ref[len(prefix) :].isdigit():
            max_num = max(max_num, int(ref[len(prefix) :]))
    return f"{prefix}{max_num + 1}"


def ensure_user_seeded(owner_email: str) -> None:
    with get_conn() as conn:
        count = conn.execute(
            "SELECT COUNT(*) AS c FROM friends WHERE owner_email = ?",
            (owner_email,),
        ).fetchone()["c"]
        if count == 0:
            _seed_demo_friends(conn, owner_email)


def reset_demo_data(owner_email: str) -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM friends WHERE owner_email = ?", (owner_email,))
        _seed_demo_friends(conn, owner_email)


def _seed_demo_friends(conn: sqlite3.Connection, owner_email: str) -> None:
    # Star demo friend: PG — engineered for a dramatic Before (N1) vs After (N1-N3 + G1) contrast
    cur = conn.execute(
        """
        INSERT INTO friends (owner_email, name, relationship, upcoming_occasion, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (owner_email, "PG", "Table Mate & Friend", "Birthday (Next Week)", "2026-09-12T09:00:00Z"),
    )
    pg_id = cur.lastrowid

    pg_notes = [
        (
            "N1",
            "2026-09-12T10:30:00Z",
            "text",
            "PG just moved into a new apartment in Tiong Bahru and mentioned loving slow weekend mornings with coffee.",
            "Moved to a new Tiong Bahru apartment; enjoys slow weekend coffee mornings.",
            [
                {"category": "lifestyle", "detail": "New apartment in Tiong Bahru"},
                {"category": "interest", "detail": "Slow weekend coffee mornings"},
            ],
        ),
        (
            "N2",
            "2026-10-03T13:15:00Z",
            "audio",
            "Voice memo after lunch: PG was raving about wanting to learn wheel-throwing pottery — said staring at screens all week makes them crave a tactile, hands-on creative hobby.",
            "Wants to learn wheel-throwing pottery for a screen-free creative hobby.",
            [
                {"category": "wishlist", "detail": "Learn wheel-throwing pottery"},
                {"category": "interest", "detail": "Hands-on screen-free creative hobbies"},
            ],
        ),
        (
            "N3",
            "2026-10-19T20:45:00Z",
            "image",
            "WhatsApp screenshot: PG sent a photo of an imperfect handmade stoneware espresso cup from a local studio and wrote 'obsessed with handmade ceramics, zero clutter though — my shelves are tiny!'",
            "Loves imperfect handmade stoneware ceramics; hates bulky clutter due to tiny shelves.",
            [
                {"category": "interest", "detail": "Handmade imperfect stoneware ceramics"},
                {"category": "constraint", "detail": "Tiny shelves — strictly zero clutter"},
            ],
        ),
    ]
    for ref_id, created_at, mode, content, summary, clues in pg_notes:
        conn.execute(
            """
            INSERT INTO notes (friend_id, ref_id, created_at, source_mode, content, summary, clues_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (pg_id, ref_id, created_at, mode, content, summary, json.dumps(clues)),
        )

    conn.execute(
        """
        INSERT INTO past_gifts (friend_id, ref_id, created_at, source_mode, item, reaction, sentiment, cost)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            pg_id,
            "G1",
            "2025-12-25T18:00:00Z",
            "text",
            "Stainless steel 2-slice toaster",
            "Smiled politely, still sitting unopened in the box 3 months later. Later joked they hate purely practical/utilitarian appliances as gifts — prefers experiences or handmade pieces with soul.",
            "disliked",
            68.0,
        ),
    )

    # Second friend: Adeline — shows multi-friend tracking
    cur2 = conn.execute(
        """
        INSERT INTO friends (owner_email, name, relationship, upcoming_occasion, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (owner_email, "Adeline", "Table Mate & Food Buddy", "Housewarming", "2026-10-01T11:00:00Z"),
    )
    adeline_id = cur2.lastrowid

    adeline_notes = [
        (
            "N1",
            "2026-10-05T19:20:00Z",
            "text",
            "Adeline is training for her first half-marathon in December and complains her recovery snacks are boring.",
            "Training for a December half-marathon; bored of standard recovery snacks.",
            [
                {"category": "interest", "detail": "Half-marathon training"},
                {"category": "lifestyle", "detail": "Needs better recovery treats"},
            ],
        ),
        (
            "N2",
            "2026-11-02T21:10:00Z",
            "audio",
            "Voice memo from dinner: Adeline is obsessed with making authentic Sichuan chili crisp at home and wants a really good mortar and pestle or specialty peppercorns.",
            "Loves cooking Sichuan chili crisp; eyeing specialty peppercorns or mortar & pestle.",
            [
                {"category": "wishlist", "detail": "Specialty Sichuan peppercorns or mortar & pestle"},
                {"category": "interest", "detail": "Homemade spicy Sichuan cooking"},
            ],
        ),
    ]
    for ref_id, created_at, mode, content, summary, clues in adeline_notes:
        conn.execute(
            """
            INSERT INTO notes (friend_id, ref_id, created_at, source_mode, content, summary, clues_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (adeline_id, ref_id, created_at, mode, content, summary, json.dumps(clues)),
        )

    conn.execute(
        """
        INSERT INTO past_gifts (friend_id, ref_id, created_at, source_mode, item, reaction, sentiment, cost)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            adeline_id,
            "G1",
            "2026-06-14T16:00:00Z",
            "text",
            "Small-batch Kampot black pepper & chili oil tasting set",
            "Literally texted me 3 times that week showing dishes she cooked with it — loves bold, high-craft pantry upgrades.",
            "loved",
            45.0,
        ),
    )


def list_friends(owner_email: str) -> list[FriendSummary]:
    ensure_user_seeded(owner_email)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT f.id, f.name, f.relationship, f.upcoming_occasion,
                   (SELECT COUNT(*) FROM notes n WHERE n.friend_id = f.id) AS note_count,
                   (SELECT COUNT(*) FROM past_gifts g WHERE g.friend_id = f.id) AS gift_count
            FROM friends f
            WHERE f.owner_email = ?
            ORDER BY f.id ASC
            """,
            (owner_email,),
        ).fetchall()
    return [
        FriendSummary(
            id=r["id"],
            name=r["name"],
            relationship=r["relationship"],
            upcomingOccasion=r["upcoming_occasion"],
            noteCount=r["note_count"],
            pastGiftCount=r["gift_count"],
        )
        for r in rows
    ]


def create_friend(
    owner_email: str, name: str, relationship: str, upcoming_occasion: str
) -> FriendSummary:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO friends (owner_email, name, relationship, upcoming_occasion, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (owner_email, name.strip(), relationship.strip(), upcoming_occasion.strip(), _now_iso()),
        )
        friend_id = cur.lastrowid
    return FriendSummary(
        id=friend_id,
        name=name.strip(),
        relationship=relationship.strip(),
        upcomingOccasion=upcoming_occasion.strip(),
        noteCount=0,
        pastGiftCount=0,
    )


def get_friend_detail(owner_email: str, friend_id: int) -> Optional[FriendDetail]:
    with get_conn() as conn:
        f = conn.execute(
            "SELECT * FROM friends WHERE id = ? AND owner_email = ?",
            (friend_id, owner_email),
        ).fetchone()
        if not f:
            return None

        note_rows = conn.execute(
            "SELECT * FROM notes WHERE friend_id = ? ORDER BY created_at ASC, id ASC",
            (friend_id,),
        ).fetchall()
        gift_rows = conn.execute(
            "SELECT * FROM past_gifts WHERE friend_id = ? ORDER BY created_at ASC, id ASC",
            (friend_id,),
        ).fetchall()

    notes = [
        NoteItem(
            id=r["id"],
            friendId=r["friend_id"],
            refId=r["ref_id"],
            createdAt=r["created_at"],
            sourceMode=r["source_mode"],
            content=r["content"],
            summary=r["summary"],
            clues=[Clue(**c) for c in json.loads(r["clues_json"] or "[]")],
            mediaPreview=r["media_preview"],
        )
        for r in note_rows
    ]
    past_gifts = [
        PastGiftItem(
            id=r["id"],
            friendId=r["friend_id"],
            refId=r["ref_id"],
            createdAt=r["created_at"],
            sourceMode=r["source_mode"],
            item=r["item"],
            reaction=r["reaction"],
            sentiment=r["sentiment"],
            cost=r["cost"],
            mediaPreview=r["media_preview"],
        )
        for r in gift_rows
    ]
    return FriendDetail(
        id=f["id"],
        name=f["name"],
        relationship=f["relationship"],
        upcomingOccasion=f["upcoming_occasion"],
        notes=notes,
        pastGifts=past_gifts,
    )


def add_note(
    owner_email: str,
    friend_id: int,
    source_mode: SourceMode,
    content: str,
    summary: str,
    clues: list[Clue],
    created_at: Optional[str] = None,
    media_preview: Optional[str] = None,
) -> Optional[NoteItem]:
    with get_conn() as conn:
        owned = conn.execute(
            "SELECT id FROM friends WHERE id = ? AND owner_email = ?",
            (friend_id, owner_email),
        ).fetchone()
        if not owned:
            return None
        ref_id = _next_ref_id(conn, "notes", "N", friend_id)
        ts = created_at or _now_iso()
        cur = conn.execute(
            """
            INSERT INTO notes (friend_id, ref_id, created_at, source_mode, content, summary, clues_json, media_preview)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                friend_id,
                ref_id,
                ts,
                source_mode,
                content,
                summary,
                json.dumps([c.model_dump() for c in clues]),
                media_preview,
            ),
        )
        note_id = cur.lastrowid

    return NoteItem(
        id=note_id,
        friendId=friend_id,
        refId=ref_id,
        createdAt=ts,
        sourceMode=source_mode,
        content=content,
        summary=summary,
        clues=clues,
        mediaPreview=media_preview,
    )


def update_note(
    owner_email: str,
    friend_id: int,
    note_id: int,
    content: str,
    summary: Optional[str] = None,
) -> Optional[NoteItem]:
    with get_conn() as conn:
        owned = conn.execute(
            "SELECT id FROM friends WHERE id = ? AND owner_email = ?",
            (friend_id, owner_email),
        ).fetchone()
        if not owned:
            return None
        row = conn.execute(
            "SELECT * FROM notes WHERE id = ? AND friend_id = ?",
            (note_id, friend_id),
        ).fetchone()
        if not row:
            return None
        new_content = content.strip()
        new_summary = summary.strip() if summary else new_content[:140]
        conn.execute(
            "UPDATE notes SET content = ?, summary = ? WHERE id = ? AND friend_id = ?",
            (new_content, new_summary, note_id, friend_id),
        )
    return NoteItem(
        id=row["id"],
        friendId=row["friend_id"],
        refId=row["ref_id"],
        createdAt=row["created_at"],
        sourceMode=row["source_mode"],
        content=new_content,
        summary=new_summary,
        clues=[Clue(**c) for c in json.loads(row["clues_json"] or "[]")],
        mediaPreview=row["media_preview"],
    )


def delete_note(owner_email: str, friend_id: int, note_id: int) -> bool:
    with get_conn() as conn:
        owned = conn.execute(
            "SELECT id FROM friends WHERE id = ? AND owner_email = ?",
            (friend_id, owner_email),
        ).fetchone()
        if not owned:
            return False
        cur = conn.execute(
            "DELETE FROM notes WHERE id = ? AND friend_id = ?",
            (note_id, friend_id),
        )
        return cur.rowcount > 0


def add_past_gift(
    owner_email: str,
    friend_id: int,
    source_mode: SourceMode,
    item: str,
    reaction: str,
    sentiment: Sentiment,
    cost: Optional[float] = None,
    created_at: Optional[str] = None,
    media_preview: Optional[str] = None,
) -> Optional[PastGiftItem]:
    with get_conn() as conn:
        owned = conn.execute(
            "SELECT id FROM friends WHERE id = ? AND owner_email = ?",
            (friend_id, owner_email),
        ).fetchone()
        if not owned:
            return None
        ref_id = _next_ref_id(conn, "past_gifts", "G", friend_id)
        ts = created_at or _now_iso()
        cur = conn.execute(
            """
            INSERT INTO past_gifts (friend_id, ref_id, created_at, source_mode, item, reaction, sentiment, cost, media_preview)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                friend_id,
                ref_id,
                ts,
                source_mode,
                item.strip(),
                reaction.strip(),
                sentiment,
                cost,
                media_preview,
            ),
        )
        gift_id = cur.lastrowid

    return PastGiftItem(
        id=gift_id,
        friendId=friend_id,
        refId=ref_id,
        createdAt=ts,
        sourceMode=source_mode,
        item=item.strip(),
        reaction=reaction.strip(),
        sentiment=sentiment,
        cost=cost,
        mediaPreview=media_preview,
    )


def update_past_gift(
    owner_email: str,
    friend_id: int,
    gift_id: int,
    item: str,
    reaction: str,
    sentiment: Sentiment,
    cost: Optional[float] = None,
) -> Optional[PastGiftItem]:
    with get_conn() as conn:
        owned = conn.execute(
            "SELECT id FROM friends WHERE id = ? AND owner_email = ?",
            (friend_id, owner_email),
        ).fetchone()
        if not owned:
            return None
        row = conn.execute(
            "SELECT * FROM past_gifts WHERE id = ? AND friend_id = ?",
            (gift_id, friend_id),
        ).fetchone()
        if not row:
            return None
        conn.execute(
            """
            UPDATE past_gifts
            SET item = ?, reaction = ?, sentiment = ?, cost = ?
            WHERE id = ? AND friend_id = ?
            """,
            (item.strip(), reaction.strip(), sentiment, cost, gift_id, friend_id),
        )
    return PastGiftItem(
        id=row["id"],
        friendId=row["friend_id"],
        refId=row["ref_id"],
        createdAt=row["created_at"],
        sourceMode=row["source_mode"],
        item=item.strip(),
        reaction=reaction.strip(),
        sentiment=sentiment,
        cost=cost,
        mediaPreview=row["media_preview"],
    )


def delete_past_gift(owner_email: str, friend_id: int, gift_id: int) -> bool:
    with get_conn() as conn:
        owned = conn.execute(
            "SELECT id FROM friends WHERE id = ? AND owner_email = ?",
            (friend_id, owner_email),
        ).fetchone()
        if not owned:
            return False
        cur = conn.execute(
            "DELETE FROM past_gifts WHERE id = ? AND friend_id = ?",
            (gift_id, friend_id),
        )
        return cur.rowcount > 0
