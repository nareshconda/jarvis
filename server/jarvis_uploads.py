"""Files and photos uploaded in Jarvis chat: saving, limits, clean-up and reading them back.

Bytes live in JARVIS_UPLOAD_DIR under random names; everything else is in the `uploads` table of jarvis.db.
The folder must be a mounted drive holding the marker file. If it isn't, nothing is written: the path would
then be the server's own disk. Every file is reached through a handle on that checked folder, never by a path."""
import jarvis_settings as cfg
import errno, io, os, re, secrets, stat, threading, time
from PIL import Image, ImageOps
from werkzeug.datastructures import FileStorage
from jarvis_db_v2 import conn

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HEIC_OK = True
except Exception:
    HEIC_OK = False


def _num(name, default):
    try:
        v = float(os.getenv(name) or default)
        return v if v > 0 else default
    except ValueError:
        return default


UPLOAD_DIR = (os.getenv("JARVIS_UPLOAD_DIR") or cfg.data_file("uploads")).rstrip("/")
MAX_TOTAL = int(_num("JARVIS_UPLOAD_MAX_GB", 15) * 1024 ** 3)
MAX_FILE = int(_num("JARVIS_UPLOAD_MAX_FILE_MB", 100) * 1024 ** 2)
MARKER = ".jarvis_uploads"
PHOTO_SIDE = 2000
SHOWN = {"image/jpeg", "image/png", "image/webp", "image/gif"}          # the only types ever shown in the page
_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}
_PICTURE_NAME = re.compile(r"\.(jpe?g|png|webp|gif|heic|heif|bmp|tiff?|avif)$", re.I)
_AUDIO_NAME = re.compile(r"\.(mp3|wav|m4a|aac|ogg|oga|opus|flac|wma|amr|webm|mp4|m4v|mov|mkv|3gp)$", re.I)
_ID = re.compile(r"[0-9a-f]{32}")

_LOCK = threading.RLock()       # counting, deleting and writing happen one at a time, so the limit always holds
_HELD = {}                      # upload id -> number of messages being sent that use it


class StoreError(Exception):
    """Can't save right now. The text is shown in the chat."""


# ------------------------------------------------------------------ database
# status: pending (being written), saved, again (points at source_id), removed (made room), deleted (its chat is
# gone, the file still has to be removed), not_kept, failed. The file on disk is named after the id.
def init_uploads():
    with conn() as db:
        db.execute("""
        CREATE TABLE IF NOT EXISTS uploads (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL,
            chat_id TEXT NOT NULL,
            message_id INTEGER,
            name TEXT NOT NULL,
            mime TEXT,
            kind TEXT,
            size INTEGER NOT NULL DEFAULT 0,
            source_id TEXT,
            status TEXT NOT NULL,
            note TEXT,
            created_at REAL NOT NULL
        )""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_uploads_chat ON uploads(chat_id)")


def _used(db):
    return db.execute("SELECT COALESCE(SUM(size),0) FROM uploads WHERE status IN ('pending','uploading','saved','deleted')").fetchone()[0]


# ------------------------------------------------------------------ the folder
def _open_store():
    """A handle on the uploads folder, or StoreError. Checked again before every use."""
    if not os.getenv("JARVIS_UPLOAD_DIR"):
        os.makedirs(UPLOAD_DIR, mode=0o700, exist_ok=True)
    fd = None
    try:
        fd = os.open(UPLOAD_DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        # a folder of your own choice can be a mounted disk: then this marker shows that the real one is there and not an empty folder
        if os.getenv("JARVIS_UPLOAD_DIR") and not stat.S_ISREG(os.stat(MARKER, dir_fd=fd, follow_symlinks=False).st_mode):
            raise StoreError("Not saved: the uploads folder isn't there")
        return fd
    except BaseException as e:
        if fd is not None:
            os.close(fd)
        if isinstance(e, OSError):
            raise StoreError("Not saved: the uploads folder isn't there") from None
        raise


def _unlink(fd, uid):
    if not _ID.fullmatch(uid or ""):
        raise ValueError("bad upload id")
    try:
        os.stat(uid, dir_fd=fd, follow_symlinks=False)    # a read-only disk refuses to delete even what isn't there
        os.unlink(uid, dir_fd=fd)                # removes a link itself, never what it points at
    except FileNotFoundError:
        pass


def _write(fd, uid, data):
    f = os.open(uid, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        view = memoryview(data)
        while view:
            view = view[os.write(f, view):]
        os.fsync(f)
    finally:
        os.close(f)


def _read(fd, uid):
    f = os.open(uid, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=fd)
    if not stat.S_ISREG(os.fstat(f).st_mode):
        os.close(f)
        raise OSError("not a file")
    return os.fdopen(f, "rb")


# ------------------------------------------------------------------ pictures
def clean_name(name):
    n = re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "", (name or "").replace("\\", "/").split("/")[-1]).strip()
    if len(n) > 180:
        stem, ext = os.path.splitext(n)
        n = stem[:160] + ext[:20]
    return n or "file"


def is_heic(name, mime, head=b""):
    return bool((mime or "").lower().startswith(("image/heic", "image/heif"))
                or re.search(r"\.hei[cf]$", name or "", re.I)
                or (head[4:8] == b"ftyp" and head[8:12] in (b"heic", b"heix", b"hevc", b"heim", b"heis", b"mif1", b"msf1")))


def for_model(files):
    """The models can't read iPhone HEIC photos, so hand them a full-size JPEG. Returns (files, names that failed)."""
    out, bad = [], []
    for f in files:
        if not f or not f.filename:
            continue
        head = f.stream.read(16)
        f.stream.seek(0)
        if not is_heic(f.filename, f.mimetype, head):
            out.append(f)
            continue
        try:
            if not HEIC_OK:
                raise ValueError("no HEIC support")
            with Image.open(f.stream) as im:
                icc, rgb = im.info.get("icc_profile"), ImageOps.exif_transpose(im).convert("RGB")
            rgb.info.clear()
            buf = io.BytesIO()
            rgb.save(buf, "JPEG", quality=93, icc_profile=icc)
            buf.seek(0)
            new = FileStorage(buf, filename=os.path.splitext(f.filename)[0] + ".jpg", content_type="image/jpeg")
            new.jarvis_name = f.filename
            out.append(new)
        except Exception as e:
            print(f"[Uploads] HEIC photo could not be opened: {type(e).__name__}")
            bad.append(clean_name(f.filename))
    return out, bad


def _small_copy(raw):
    """(bytes, type): at most PHOTO_SIDE on the long side, the right way up, without location or other details."""
    with Image.open(io.BytesIO(raw)) as im:
        kind, frames = im.format, getattr(im, "n_frames", 1)
        if kind == "GIF":
            im.verify()
            return raw, "image/gif"
        if kind in ("WEBP", "PNG") and frames > 1:               # keep it moving
            buf = io.BytesIO()
            im.save(buf, kind, save_all=True, exif=b"", xmp=b"")
            return buf.getvalue(), "image/" + kind.lower()
        icc = im.info.get("icc_profile")
        side = PHOTO_SIDE if max(im.size) < 3 * min(im.size) else PHOTO_SIDE * 3     # long screenshots stay readable
        if max(im.size) > side:
            im.thumbnail((side, side), Image.Resampling.LANCZOS)
        out = ImageOps.exif_transpose(im)
        out.load()
        out.info.clear()
        buf = io.BytesIO()
        if kind == "PNG":
            out.save(buf, "PNG", icc_profile=icc)
            return buf.getvalue(), "image/png"
        if kind == "WEBP":
            out.save(buf, "WEBP", quality=88, icc_profile=icc)
            return buf.getvalue(), "image/webp"
        out.convert("RGB").save(buf, "JPEG", quality=88, optimize=True, icc_profile=icc)
        return buf.getvalue(), "image/jpeg"


def _prepare(f):
    """(name, type, kind, bytes or None, why not)"""
    name, mime = clean_name(getattr(f, "jarvis_name", None) or f.filename), (f.mimetype or "").lower()
    picture = (mime.startswith("image/") and "svg" not in mime) or bool(_PICTURE_NAME.search(name))
    kind = "image" if picture else "audio" if mime.startswith(("audio/", "video/")) or _AUDIO_NAME.search(name) else "file"
    f.stream.seek(0, os.SEEK_END)
    size = f.stream.tell()
    f.stream.seek(0)
    limit = f"Not saved: over the {MAX_FILE / 1024 ** 2:g} MB limit for one file"
    if size > MAX_FILE:
        return name, mime, kind, None, limit
    raw = f.stream.read()
    f.stream.seek(0)
    if not picture:
        return name, mime or "application/octet-stream", kind, raw, None
    try:
        data, mime = _small_copy(raw)
    except Exception as e:
        print(f"[Uploads] picture could not be processed: {type(e).__name__}")
        return name, mime, "file", None, "Not saved: the picture couldn't be read"
    return (name, mime, kind, data, None) if len(data) <= MAX_FILE else (name, mime, kind, None, limit)


# ------------------------------------------------------------------ saving
def _make_room(db, fd, need):
    """Remove the oldest uploads until `need` more bytes fit. Removes nothing if that can't be enough."""
    over = _used(db) + need - MAX_TOTAL
    if over <= 0:
        return
    pick, freed = [], 0
    for r in db.execute("SELECT id, size FROM uploads WHERE status='saved' ORDER BY created_at, rowid"):
        if freed >= over:
            break
        if r["id"] not in _HELD:
            pick.append(r["id"])
            freed += r["size"]
    if freed < over:
        raise StoreError(f"Not saved: it doesn't fit in the {MAX_TOTAL / 1024 ** 3:g} GB for uploads")
    for uid in pick:
        _unlink(fd, uid)
        db.execute("UPDATE uploads SET status='removed' WHERE id=?", (uid,))
        db.commit()


def _hold(uid, held):
    _HELD[uid] = _HELD.get(uid, 0) + 1
    held.append(uid)


def release(held):
    """The message has been answered: its files count like any other from now on."""
    with _LOCK:
        for uid in held or []:
            n = _HELD.get(uid, 0) - 1
            if n > 0:
                _HELD[uid] = n
            else:
                _HELD.pop(uid, None)


def save_for_message(username, chat_id, message_id, files, keep=True, failed=(), held=None):
    """Attach the files of one message to it. Never raises: a file that can't be saved says why in the chat."""
    held = held if held is not None else []

    def note(name, mime, kind, status, why=None, source=None):
        with conn() as db:
            db.execute("INSERT INTO uploads(id,username,chat_id,message_id,name,mime,kind,source_id,status,note,created_at) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (secrets.token_hex(16), username, chat_id, message_id, name, mime,
                                                         kind, source, status, why, time.time()))

    for name in failed:
        try:
            note(name, "image/heic", "file", "failed", "This HEIC photo couldn't be opened")
        except Exception as e:
            print(f"[Uploads] could not note a file: {type(e).__name__}")
    for f in files:
        try:
            again = getattr(f, "jarvis_again", None)
            if again:
                note(again["name"], again["mime"], again["kind"], "again", source=again["id"])
                continue
            if not keep:
                note(clean_name(getattr(f, "jarvis_name", None) or f.filename), f.mimetype, "file", "not_kept", "Not kept")
                continue
            name, mime, kind, data, why = _prepare(f)
            if data is None:
                note(name, mime, kind, "failed", why)
                continue
            try:
                _store(username, chat_id, message_id, name, mime, kind, data, held)
            except StoreError as e:
                note(name, mime, kind, "failed", str(e))
        except Exception as e:
            print(f"[Uploads] a file was not saved: {type(e).__name__}: {e}")
        finally:
            try:
                f.stream.seek(0)
            except Exception:
                pass


def _store(username, chat_id, message_id, name, mime, kind, data, held):
    uid = secrets.token_hex(16)
    with _LOCK:
        fd, db = _open_store(), conn()
        try:
            if not db.execute("SELECT 1 FROM chats WHERE id=? AND username=?", (chat_id, username)).fetchone():
                raise StoreError("Not saved: this chat isn't saved")
            _make_room(db, fd, len(data))
            # the row comes first, so a file on disk always has one, even after a power cut
            db.execute("INSERT INTO uploads(id,username,chat_id,message_id,name,mime,kind,size,status,created_at) "
                       "VALUES(?,?,?,?,?,?,?,?,'pending',?)",
                       (uid, username, chat_id, message_id, name, mime, kind, len(data), time.time()))
            db.commit()
            try:
                _write(fd, uid, data)
            except OSError as e:
                try:
                    _unlink(fd, uid)
                    db.execute("DELETE FROM uploads WHERE id=?", (uid,))
                    db.commit()
                except OSError:                  # stays 'pending' but out of the chat: cleanup() removes it later
                    db.execute("UPDATE uploads SET message_id=NULL WHERE id=?", (uid,))
                    db.commit()
                raise StoreError({errno.ENOSPC: "Not saved: the HDD is full", errno.EDQUOT: "Not saved: the HDD is full",
                                  errno.EROFS: "Not saved: the HDD is read-only"}.get(e.errno, "Not saved: the HDD had an error")) from None
            done = db.execute("UPDATE uploads SET status='saved' WHERE id=? AND status='pending'", (uid,)).rowcount
            db.commit()
            if done:
                _hold(uid, held)
            else:                                # the chat was deleted meanwhile
                _unlink(fd, uid)
                db.execute("DELETE FROM uploads WHERE id=?", (uid,))
                db.commit()
        except OSError:                          # making room failed
            raise StoreError("Not saved: the HDD had an error or is read-only") from None
        finally:
            db.close()
            os.close(fd)


# ------------------------------------------------------------------ reading back
def open_file(uid, username):
    """(row, open file, size), or None if it isn't there or isn't theirs. StoreError when the HDD is away."""
    if not username or not _ID.fullmatch(uid or ""):
        return None
    with conn() as db:                           # the user must own the file and its chat
        row = db.execute("SELECT u.* FROM uploads u JOIN chats c ON c.id=u.chat_id WHERE u.id=? AND u.username=? "
                         "AND c.username=? AND u.status='saved'", (uid, username, username)).fetchone()
    if not row:
        return None
    fd = _open_store()
    try:
        f = _read(fd, uid)
        return dict(row), f, os.fstat(f.fileno()).st_size
    except FileNotFoundError:
        return None
    except OSError:
        raise StoreError("The HDD had an error") from None
    finally:
        os.close(fd)


def download_name(row):
    ext = _EXT.get(row["mime"])
    same = (".jpg", ".jpeg") if ext == ".jpg" else (ext or "",)
    if row["kind"] != "image" or not ext or row["name"].lower().endswith(same):
        return row["name"]
    return os.path.splitext(row["name"])[0] + ext


def load_again(ids, username, held):
    """Saved files to use in a new message, as if they had just been uploaded. None if one is no longer there."""
    out = []
    for uid in list(dict.fromkeys(ids))[:20]:
        with _LOCK:                              # held at once, so making room can't remove it
            got = open_file(uid, username)
            if not got:
                return None
            _hold(uid, held)
        row, f, _size = got
        with f:
            data = f.read()
        fs = FileStorage(io.BytesIO(data), filename=download_name(row), content_type=row["mime"])
        fs.jarvis_again = {"id": uid, "name": row["name"], "mime": row["mime"], "kind": row["kind"]}
        out.append(fs)
    return out


def files_by_message(chat_id, username):
    """message id -> what the chat page shows for each file of that message."""
    with conn() as db:
        rows = db.execute(
            "SELECT u.*, s.status AS s_status, s.size AS s_size FROM uploads u LEFT JOIN uploads s ON s.id=u.source_id "
            "WHERE u.chat_id=? AND u.username=? AND u.status!='deleted' ORDER BY u.created_at, u.rowid",
            (chat_id, username)).fetchall()
    out = {}
    for r in rows:
        again = r["status"] == "again"
        status = (r["s_status"] or "deleted") if again else r["status"]
        note = {"saved": None, "pending": "Saving", "removed": "Removed to free up space",
                "deleted": "Deleted with its chat"}.get(status, r["note"])
        out.setdefault(r["message_id"], []).append({
            "id": (r["source_id"] if again else r["id"]) if status == "saved" else None, "name": r["name"],
            "type": r["mime"] or "", "size": (r["s_size"] if again else r["size"]) or 0, "kind": r["kind"], "note": note})
    return out


def usage():
    with conn() as db:
        used = _used(db)
    try:
        os.close(_open_store())
        ok = True
    except StoreError:
        ok = False
    return {"used": used, "limit": MAX_TOTAL, "ok": ok}


# ------------------------------------------------------------------ clean-up
def cleanup(startup=False):
    """Remove files of deleted chats, half-written files, and files whose message was never saved.
    Only files with a row in the database are touched. Waits for the next round when the HDD is away."""
    with _LOCK:
        db, fd, n = conn(), None, 0
        try:
            old = time.time() - 3600
            rows = db.execute(
                "SELECT id, status FROM uploads u WHERE status='deleted' OR (status='pending' AND (? OR created_at<?)) "
                "OR (created_at<? AND status!='uploading' AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.id=u.message_id AND m.chat_id=u.chat_id))",
                (1 if startup else 0, old, old)).fetchall()
            for r in rows:
                if r["status"] in ("deleted", "pending", "saved"):
                    if fd is None:
                        fd = _open_store()
                    _unlink(fd, r["id"])
                db.execute("DELETE FROM uploads WHERE id=?", (r["id"],))
                db.commit()
                n += 1
        except (StoreError, OSError) as e:
            print(f"[Uploads] clean-up will try again later: {type(e).__name__}")
        finally:
            if fd is not None:
                os.close(fd)
            db.close()
        return n


def start():
    init_uploads()

    def loop():
        first = True
        while True:
            try:
                cleanup(startup=first)
            except Exception as e:
                print(f"[Uploads] clean-up failed: {type(e).__name__}: {e}")
            first = False
            time.sleep(900)
    threading.Thread(target=loop, daemon=True).start()
