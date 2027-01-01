"""The chats: one SQLite file."""
import sqlite3, uuid, time

import jarvis_settings as cfg

DB_PATH = cfg.DB_PATH

def conn():
    c = sqlite3.connect(DB_PATH, timeout=30)   # wait out short locks (e.g. old pod during a rolling restart)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    with conn() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS chats (
            id TEXT PRIMARY KEY,
            username TEXT,
            title TEXT,
            is_pinned INTEGER DEFAULT 0,
            created_at INTEGER,
            updated_at INTEGER
        )""")
        
        # Migration 1: Add is_pinned (will fail safely if it already exists)
        try:
            db.execute("ALTER TABLE chats ADD COLUMN is_pinned INTEGER DEFAULT 0")
        except sqlite3.OperationalError:
            pass
            
        # Migration 2: Add username (will fail safely if it already exists)
        try:
            db.execute("ALTER TABLE chats ADD COLUMN username TEXT")
        except sqlite3.OperationalError:
            pass
            
        # Migration 3: Chats from before there were users belong to the owner
        try:
            db.execute("UPDATE chats SET username=? WHERE username IS NULL", (cfg.OWNER,))
        except sqlite3.OperationalError as e:
            print(f"DB Update Error: {e}")

        db.execute("""
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            html TEXT,
            created_at INTEGER NOT NULL,
            FOREIGN KEY(chat_id) REFERENCES chats(id)
        )""")

    # Migration 4 (coding v2): extracted text of files attached to a user turn, so follow-up
    # questions can still see the file. Additive + nullable: older code simply ignores it.
    # Retries on "database is locked" (the old pod still holds the DB during a rolling restart).
    ensure_attachments_column()


def _has_column(table, col):
    with conn() as db:
        return any(r[1] == col for r in db.execute(f"PRAGMA table_info({table})"))


def ensure_attachments_column(tries=10):
    for i in range(tries):
        try:
            if _has_column("messages", "attachments"):
                return True
            with sqlite3.connect(DB_PATH, timeout=30) as db:
                db.execute("ALTER TABLE messages ADD COLUMN attachments TEXT")
            return True
        except sqlite3.OperationalError as e:
            if "duplicate column" in str(e).lower():
                return True
            print(f"[DB] attachments column migration retry {i + 1}/{tries}: {e}")
            time.sleep(2)
    return False

def create_chat(username, title="New chat"):
    chat_id = str(uuid.uuid4())
    now = int(time.time())
    with conn() as db:
        db.execute(
            "INSERT INTO chats(id,username,title,created_at,updated_at) VALUES(?,?,?,?,?)",
            (chat_id, username, title, now, now)
        )
    return chat_id

def list_chats(username):
    with conn() as db:
        rows = db.execute(
            "SELECT * FROM chats WHERE username=? ORDER BY is_pinned DESC, updated_at DESC",
            (username,)
        ).fetchall()
    return [dict(r) for r in rows]

def get_chat_name(chat_id: str, username: str = None):
    """Retrieves a single chat's details by ID (scoped to username if given)."""
    with conn() as db:
        if username:
            chat = db.execute("SELECT id, title FROM chats WHERE id=? AND username=?", (chat_id, username)).fetchone()
        else:
            chat = db.execute("SELECT id, title FROM chats WHERE id=?", (chat_id,)).fetchone()
    return dict(chat) if chat else None

def get_messages(chat_id, limit=200, username: str = None, latest: bool = False,
                 with_attachments: bool = False, with_id: bool = False):
    """Messages of a chat in chronological order.
    latest=False keeps the original behaviour (the FIRST `limit` messages); latest=True returns the
    NEWEST `limit` messages (what an LLM context needs). with_attachments adds the attachments column."""
    if with_attachments and not _has_column("messages", "attachments"):
        with_attachments = False            # migration not applied yet: degrade instead of failing the chat
    cols = "role, content, html, created_at" + (", attachments" if with_attachments else "")
    with conn() as db:
        if username:
            owner = db.execute("SELECT 1 FROM chats WHERE id=? AND username=?", (chat_id, username)).fetchone()
            if not owner:
                return []
        if latest:
            rows = db.execute(f"""
                SELECT {cols}{", id" if with_id else ""} FROM (
                    SELECT id, {cols} FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT ?
                ) ORDER BY id ASC
            """, (chat_id, limit)).fetchall()
        else:
            rows = db.execute(f"""
                SELECT {cols}{", id" if with_id else ""}
                FROM messages
                WHERE chat_id=?
                ORDER BY id ASC
                LIMIT ?
            """, (chat_id, limit)).fetchall()
    return [dict(r) for r in rows]


def set_last_user_attachments(chat_id, attachments: str):
    """Attach extracted file text to the newest user message of a chat."""
    if not ensure_attachments_column(tries=1):
        return
    with conn() as db:
        row = db.execute("SELECT id FROM messages WHERE chat_id=? AND role='user' ORDER BY id DESC LIMIT 1",
                         (chat_id,)).fetchone()
        if row:
            db.execute("UPDATE messages SET attachments=? WHERE id=?", (attachments, row["id"]))

def add_message(chat_id, role, content, html=None):
    now = int(time.time())
    with conn() as db:
        new_id = db.execute(
            "INSERT INTO messages(chat_id,role,content,html,created_at) VALUES(?,?,?,?,?)",
            (chat_id, role, content, html, now)
        ).lastrowid
        db.execute("UPDATE chats SET updated_at=? WHERE id=?", (now, chat_id))
    return new_id

def rename_chat(chat_id: str, title: str, username: str = None):
    now = int(time.time())
    with conn() as db:
        if username:
            db.execute("UPDATE chats SET title=?, updated_at=? WHERE id=? AND username=?", (title, now, chat_id, username))
        else:
            db.execute("UPDATE chats SET title=?, updated_at=? WHERE id=?", (title, now, chat_id))

def delete_chat(chat_id: str, username: str = None):
    with conn() as db:
        if username:
            owner = db.execute("SELECT 1 FROM chats WHERE id=? AND username=?", (chat_id, username)).fetchone()
            if not owner:
                return
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='uploads'").fetchone():
            # files on disk are removed by jarvis_uploads.cleanup(), which needs their rows until then
            db.execute("DELETE FROM uploads WHERE chat_id=? AND status NOT IN ('saved','pending','uploading','deleted')", (chat_id,))
            db.execute("UPDATE uploads SET status='deleted' WHERE chat_id=?", (chat_id,))
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='meetings'").fetchone():
            db.execute("DELETE FROM meetings WHERE chat_id=?", (chat_id,))      # transcripts and summaries of recordings
        db.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
        db.execute("DELETE FROM chats WHERE id=?", (chat_id,))

def maybe_autotitle(chat_id):
    """Optional: use first user message as title if title is still 'New chat'."""
    with conn() as db:
        chat = db.execute("SELECT title FROM chats WHERE id=?", (chat_id,)).fetchone()
        if not chat:
            return
        if (chat["title"] or "").strip().lower() != "new chat":
            return

        first_user = db.execute("""
            SELECT content FROM messages
            WHERE chat_id=? AND role='user'
            ORDER BY id ASC LIMIT 1
        """, (chat_id,)).fetchone()

        if first_user and first_user["content"]:
            title = first_user["content"].strip().splitlines()[0][:42]
            db.execute("UPDATE chats SET title=? WHERE id=?", (title, chat_id))

def toggle_pin_chat(chat_id: str, username: str = None):
    with conn() as db:
        if username:
            current = db.execute("SELECT is_pinned FROM chats WHERE id=? AND username=?", (chat_id, username)).fetchone()
        else:
            current = db.execute("SELECT is_pinned FROM chats WHERE id=?", (chat_id,)).fetchone()
        if current:
            # Flip 0 to 1, or 1 to 0
            new_status = 1 if current["is_pinned"] == 0 else 0
            db.execute("UPDATE chats SET is_pinned=? WHERE id=?", (new_status, chat_id))
            return new_status
    return None