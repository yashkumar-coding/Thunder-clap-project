from __future__ import annotations

import base64
import html
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncGenerator
from urllib.parse import urlsplit, urlunsplit

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup

from database import connect, init_db


ROOT = Path(__file__).resolve().parent
UPLOAD_DIR = ROOT / "uploads"
LEGACY_UPLOAD_DIR = ROOT / "static" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
SESSION_SECRET = os.environ.get("THUNDER_CLAP_SECRET") or secrets.token_hex(32)
SESSION_COOKIE = "thunder_clap_session"
MAX_UPLOAD_SIZE = 50 * 1024 * 1024
PASSWORD_ITERATIONS = 260_000
CREATOR_INFO = {
    "name": "Yash Shakya",
    "tagline": "Personal project & creative space",
    "handle": "",
    "social_url": "",
    "contact_note": "",
}
IMAGE_TYPES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "gif": "image/gif", "webp": "image/webp"}
VIDEO_TYPES = {"mp4": "video/mp4", "webm": "video/webm", "mov": "video/quicktime"}
AUDIO_TYPES = {"mp3": "audio/mpeg", "wav": "audio/wav", "ogg": "audio/ogg", "m4a": "audio/mp4"}
DOCUMENT_TYPES = {
    "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "zip"
}
MEDIA_CONTENT_TYPES = {**IMAGE_TYPES, **VIDEO_TYPES, **AUDIO_TYPES, "pdf": "application/pdf"}
MEDIA_NAMES = {
    "jpg": ("Image", "▧", "image"),
    "jpeg": ("Image", "▧", "image"),
    "png": ("Image", "▧", "image"),
    "gif": ("GIF", "▧", "image"),
    "webp": ("Image", "▧", "image"),
    "mp4": ("Video", "▶", "video"),
    "webm": ("Video", "▶", "video"),
    "mov": ("Video", "▶", "video"),
    "mp3": ("Audio", "♫", "audio"),
    "wav": ("Audio", "♫", "audio"),
    "ogg": ("Audio", "♫", "audio"),
    "m4a": ("Audio", "♫", "audio"),
    "pdf": ("PDF", "PDF", "pdf"),
    "doc": ("Word", "W", "word"),
    "docx": ("Word", "W", "word"),
    "xls": ("Excel", "X", "excel"),
    "xlsx": ("Excel", "X", "excel"),
    "ppt": ("PowerPoint", "P", "powerpoint"),
    "pptx": ("PowerPoint", "P", "powerpoint"),
    "txt": ("Text file", "TXT", "text"),
    "zip": ("ZIP archive", "ZIP", "archive"),
}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncGenerator[None, None]:
    init_db()
    yield


app = FastAPI(title="Thunder Clap", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
templates = Jinja2Templates(directory=ROOT / "templates")


def make_session(user_id: int, boss_mode: bool = False) -> tuple[str, str]:
    csrf_token = secrets.token_urlsafe(24)
    payload = f"{user_id}:{csrf_token}:{int(boss_mode)}".encode()
    encoded = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    signature = hmac.new(SESSION_SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
    return f"{encoded}.{signature}", csrf_token


def session_values(request: Request) -> tuple[int | None, str | None, bool]:
    value = request.cookies.get(SESSION_COOKIE, "")
    try:
        encoded, signature = value.rsplit(".", 1)
        expected = hmac.new(SESSION_SECRET.encode(), encoded.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None, None, False
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
        values = payload.split(":", 2)
        user_id, csrf_token = values[:2]
        boss_mode = len(values) == 3 and values[2] == "1"
        return int(user_id), csrf_token, boss_mode
    except (ValueError, UnicodeDecodeError):
        return None, None, False


def get_viewer(request: Request) -> sqlite3.Row | None:
    user_id, _, _ = session_values(request)
    if user_id is None:
        return None
    with connect() as db:
        return db.execute(
            """SELECT id, username, display_name, bio, is_active, is_boss
               FROM users WHERE id = ? AND is_active = 1""",
            (user_id,),
        ).fetchone()


def csrf_is_valid(request: Request, submitted: str) -> bool:
    _, expected, _ = session_values(request)
    return expected is not None and hmac.compare_digest(expected, submitted)


def redirect(path: str, *, delete_cookie: bool = False) -> RedirectResponse:
    response = RedirectResponse(path, status_code=303)
    if delete_cookie:
        response.delete_cookie(SESSION_COOKIE, path="/")
    return response


def page_context(request: Request, **values: Any) -> dict[str, Any]:
    _, csrf_token, mode = session_values(request)
    viewer = get_viewer(request)
    return {
        "request": request,
        "viewer": viewer,
        "boss_mode": bool(viewer and viewer["is_boss"] and mode),
        "csrf_token": csrf_token or "",
        "boss_error": request.query_params.get("boss_error"),
        "creator_info": CREATOR_INFO,
        **values,
    }


def is_deactivated_session(request: Request) -> bool:
    user_id, _, _ = session_values(request)
    if user_id is None:
        return False
    with connect() as db:
        user = db.execute("SELECT is_active FROM users WHERE id = ?", (user_id,)).fetchone()
    return user is not None and not user["is_active"]


def login_redirect(request: Request) -> RedirectResponse:
    if is_deactivated_session(request):
        return redirect(
            "/login?error=This+account+has+been+deactivated+by+the+Boss",
            delete_cookie=True,
        )
    return redirect("/login")


def active_boss(request: Request) -> sqlite3.Row | None:
    viewer = get_viewer(request)
    _, _, boss_mode = session_values(request)
    return viewer if viewer and viewer["is_boss"] and boss_mode else None


def remove_uploaded_file(filename: str) -> None:
    if not re.fullmatch(r"[a-f0-9]{32}(?:\.[a-z0-9]{1,12})?", filename):
        return
    for directory in (UPLOAD_DIR, LEGACY_UPLOAD_DIR):
        candidate = directory / filename
        if candidate.is_file():
            candidate.unlink()


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PASSWORD_ITERATIONS)
    return f"{salt.hex()}${digest.hex()}"


def password_matches(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split("$", 1)
        digest = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), PASSWORD_ITERATIONS
        )
        return hmac.compare_digest(digest.hex(), digest_hex)
    except ValueError:
        return False


def file_metadata(filename: str) -> tuple[str, str, str, str]:
    extension = Path(filename).suffix.lower().lstrip(".")
    label, icon, badge = MEDIA_NAMES.get(extension, ("File", "FILE", "generic"))
    if extension in IMAGE_TYPES:
        media_type = "image"
    elif extension in VIDEO_TYPES:
        media_type = "video"
    elif extension in AUDIO_TYPES:
        media_type = "audio"
    elif extension in DOCUMENT_TYPES:
        media_type = "document"
    else:
        media_type = "file"
    return media_type, label, icon, badge


def format_file_size(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    if size < 1024 * 1024 * 1024:
        return f"{size / (1024 * 1024):.1f} MB"
    return f"{size / (1024 * 1024 * 1024):.1f} GB"


def normalize_link(value: str) -> str | None:
    value = value.strip()
    if not value:
        return ""
    if len(value) > 2048 or any(char.isspace() or ord(char) < 32 for char in value):
        return None
    if not re.match(r"^https?://", value, re.IGNORECASE):
        value = f"https://{value}"
    try:
        parsed = urlsplit(value)
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
        ):
            return None
        parsed.port
    except ValueError:
        return None
    return urlunsplit(parsed)


def link_preview(url: str) -> dict[str, str] | None:
    if not url:
        return None
    host = urlsplit(url).hostname or ""
    return {"url": url, "domain": host.lower()}


def linkify_caption(caption: str) -> Markup:
    url_pattern = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)
    parts: list[str] = []
    position = 0
    for match in url_pattern.finditer(caption):
        raw_url = match.group(0)
        url = raw_url.rstrip(".,!?;:)]}")
        if not url:
            continue
        end = match.start() + len(url)
        escaped_url = html.escape(url, quote=True)
        parts.append(html.escape(caption[position:match.start()]))
        parts.append(
            f'<a href="{escaped_url}" target="_blank" rel="noopener noreferrer">'
            f"{html.escape(url)}</a>"
        )
        position = end
    parts.append(html.escape(caption[position:]))
    return Markup("".join(parts))


def load_posts(
    viewer_id: int | None,
    *,
    user_id: int | None = None,
    include_all_comments: bool = False,
) -> list[dict[str, Any]]:
    query = """
        SELECT posts.id, posts.image, posts.caption, posts.created_at,
               posts.media_type, posts.original_filename, posts.file_size, posts.link_url,
               users.id AS user_id, users.username, users.display_name,
               users.is_boss AS author_is_boss,
               (SELECT COUNT(*) FROM likes WHERE likes.post_id = posts.id) AS like_count,
               (SELECT COUNT(*) FROM comments WHERE comments.post_id = posts.id) AS comment_count,
               EXISTS(SELECT 1 FROM likes WHERE likes.post_id = posts.id AND likes.user_id = ?) AS liked
        FROM posts
        JOIN users ON users.id = posts.user_id
    """
    parameters: list[Any] = [viewer_id or -1]
    query += " WHERE users.is_active = 1"
    if user_id is not None:
        query += " AND posts.user_id = ?"
        parameters.append(user_id)
    query += " ORDER BY posts.created_at DESC, posts.id DESC"
    with connect() as db:
        posts = [dict(row) for row in db.execute(query, parameters).fetchall()]
        for post in posts:
            post["media_url"] = f"/media/{post['image']}" if post["image"] else ""
            post["formatted_size"] = format_file_size(post["file_size"])
            extension = Path(post["original_filename"]).suffix.lower().lstrip(".")
            label, icon, badge = MEDIA_NAMES.get(extension, ("File", "FILE", "generic"))
            post["file_label"] = label
            post["file_icon"] = icon
            post["file_badge"] = badge
            post["caption_html"] = linkify_caption(post["caption"])
            post["link_preview"] = link_preview(post["link_url"])
            comment_query = """SELECT comments.id, comments.body, comments.created_at,
                                      users.id AS user_id, users.username,
                                      users.is_boss AS author_is_boss
                               FROM comments JOIN users ON users.id = comments.user_id
                               WHERE comments.post_id = ? AND users.is_active = 1
                               ORDER BY comments.created_at ASC"""
            if not include_all_comments:
                comment_query += " LIMIT 4"
            post["comments"] = [
                dict(row)
                for row in db.execute(comment_query, (post["id"],)).fetchall()
            ]
    return posts


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    viewer = get_viewer(request)
    _, _, boss_mode = session_values(request)
    posts = (
        load_posts(
            viewer["id"],
            include_all_comments=bool(viewer["is_boss"] and boss_mode),
        )
        if viewer
        else []
    )
    message = request.query_params.get("message")
    if not message and is_deactivated_session(request):
        message = "This account has been deactivated by the Boss"
    response = templates.TemplateResponse(
        request=request,
        name="index.html",
        context=page_context(request, posts=posts, message=message),
    )
    if is_deactivated_session(request):
        response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request) -> HTMLResponse:
    if get_viewer(request):
        return redirect("/")
    return templates.TemplateResponse(
        request=request,
        name="register.html",
        context=page_context(request, error=request.query_params.get("error")),
    )


@app.post("/register")
def register(
    username: str = Form(...),
    display_name: str = Form(...),
    password: str = Form(...),
) -> RedirectResponse:
    username = username.strip().lower()
    display_name = display_name.strip()
    if not re.fullmatch(r"[a-z0-9_]{3,24}", username):
        return redirect("/register?error=Choose+a+username+with+3-24+letters%2C+numbers+or+underscores.")
    if not display_name or len(display_name) > 60:
        return redirect("/register?error=Enter+a+display+name+up+to+60+characters.")
    if len(password) < 8 or len(password) > 128:
        return redirect("/register?error=Your+password+must+be+8-128+characters.")

    try:
        with connect() as db:
            cursor = db.execute(
                "INSERT INTO users (username, display_name, password_hash) VALUES (?, ?, ?)",
                (username, display_name, password_hash(password)),
            )
            user_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        return redirect("/register?error=That+username+is+already+taken.")

    session, _ = make_session(user_id)
    response = redirect("/")
    response.set_cookie(
        SESSION_COOKIE,
        session,
        httponly=True,
        samesite="lax",
        secure=os.environ.get("THUNDER_CLAP_COOKIE_SECURE") == "1",
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return response


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> HTMLResponse:
    if get_viewer(request):
        return redirect("/")
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context=page_context(request, error=request.query_params.get("error")),
    )


@app.post("/login")
def login(
    username: str = Form(...), password: str = Form(...)
) -> RedirectResponse:
    with connect() as db:
        user = db.execute(
            "SELECT id, password_hash, is_active FROM users WHERE username = ?",
            (username.strip().lower(),),
        ).fetchone()
    if user is not None and not user["is_active"]:
        return redirect(
            "/login?error=This+account+has+been+deactivated+by+the+Boss",
            delete_cookie=True,
        )
    if user is None or not password_matches(password, user["password_hash"]):
        return redirect("/login?error=That+username+and+password+didn%27t+match.")
    session, _ = make_session(user["id"])
    response = redirect("/")
    response.set_cookie(
        SESSION_COOKIE,
        session,
        httponly=True,
        samesite="lax",
        secure=os.environ.get("THUNDER_CLAP_COOKIE_SECURE") == "1",
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return response


@app.post("/logout")
def logout(request: Request, csrf_token: str = Form(...)) -> RedirectResponse:
    if not csrf_is_valid(request, csrf_token):
        return redirect("/")
    return redirect("/login", delete_cookie=True)


@app.post("/posts")
async def create_post(
    request: Request,
    image: UploadFile | None = File(None),
    caption: str = Form(""),
    link_url: str = Form(""),
    csrf_token: str = Form(...),
) -> RedirectResponse:
    viewer = get_viewer(request)
    if viewer is None:
        return login_redirect(request)
    if not csrf_is_valid(request, csrf_token):
        return redirect("/?message=Your+session+expired.+Please+try+again.")
    caption = caption.strip()
    if len(caption) > 2000:
        return redirect("/?message=Captions+must+be+2000+characters+or+less.")
    link_url = normalize_link(link_url)
    if link_url is None:
        return redirect("/?message=Enter+a+valid+HTTP+or+HTTPS+link.")
    upload_name = (
        re.split(r"[\\/]", image.filename or "")[-1] if image is not None else ""
    )
    upload_name = "".join(char for char in upload_name if char.isprintable())[:255]
    if image is not None and upload_name:
        content = await image.read(MAX_UPLOAD_SIZE + 1)
        if len(content) > MAX_UPLOAD_SIZE:
            return redirect("/?message=Files+must+be+50+MB+or+smaller.")
        if not content:
            return redirect("/?message=Choose+a+non-empty+file+to+upload.")
        media_type, _, _, _ = file_metadata(upload_name)
        suffix = Path(upload_name).suffix.lower()
        if not re.fullmatch(r"\.[a-z0-9]{1,12}", suffix):
            suffix = ""
        filename = f"{uuid.uuid4().hex}{suffix}"
        stored_path = UPLOAD_DIR / filename
        stored_path.write_bytes(content)
        try:
            with connect() as db:
                db.execute(
                    """INSERT INTO posts
                       (user_id, image, caption, media_type, original_filename, file_size, link_url)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        viewer["id"],
                        filename,
                        caption,
                        media_type,
                        upload_name,
                        len(content),
                        link_url,
                    ),
                )
        except Exception:
            stored_path.unlink(missing_ok=True)
            raise
    elif link_url:
        with connect() as db:
            db.execute(
                """INSERT INTO posts
                   (user_id, image, caption, media_type, original_filename, file_size, link_url)
                   VALUES (?, '', ?, 'link', '', 0, ?)""",
                (viewer["id"], caption, link_url),
            )
    else:
        return redirect("/?message=Choose+a+file+or+add+a+link+before+posting.")
    return redirect("/")


@app.get("/media/{filename}")
def serve_media(filename: str, download: bool = False) -> FileResponse:
    if not re.fullmatch(r"[a-f0-9]{32}(?:\.[a-z0-9]{1,12})?", filename):
        raise HTTPException(status_code=404, detail="File not found")
    with connect() as db:
        post = db.execute(
            "SELECT original_filename FROM posts WHERE image = ? AND image != ''",
            (filename,),
        ).fetchone()
    if post is None:
        raise HTTPException(status_code=404, detail="File not found")
    path = UPLOAD_DIR / filename
    if not path.is_file():
        path = LEGACY_UPLOAD_DIR / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    extension = Path(post["original_filename"] or filename).suffix.lower().lstrip(".")
    content_type = MEDIA_CONTENT_TYPES.get(extension, "application/octet-stream")
    inline = extension in MEDIA_CONTENT_TYPES
    return FileResponse(
        path,
        media_type=content_type,
        filename=post["original_filename"] if download or not inline else None,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@app.post("/boss/activate")
def activate_boss_mode(
    request: Request,
    password: str = Form(...),
    csrf_token: str = Form(...),
) -> RedirectResponse:
    viewer = get_viewer(request)
    if viewer is None:
        return login_redirect(request)
    if not csrf_is_valid(request, csrf_token):
        return redirect("/?boss_error=Your+session+expired")
    if viewer["is_boss"]:
        session, _ = make_session(viewer["id"], boss_mode=True)
    else:
        boss_password = os.environ.get("THUNDER_CLAP_BOSS_PASSWORD", "")
        if not boss_password:
            return redirect("/?boss_error=Boss+Mode+is+not+configured")
        if not hmac.compare_digest(password, boss_password):
            return redirect("/?boss_error=Invalid+Boss+Password")
        with connect() as db:
            db.execute("UPDATE users SET is_boss = 1 WHERE id = ?", (viewer["id"],))
        session, _ = make_session(viewer["id"], boss_mode=True)
    response = redirect("/boss")
    response.set_cookie(
        SESSION_COOKIE,
        session,
        httponly=True,
        samesite="lax",
        secure=os.environ.get("THUNDER_CLAP_COOKIE_SECURE") == "1",
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return response


@app.post("/boss/enter")
def enter_boss_mode(request: Request, csrf_token: str = Form(...)) -> RedirectResponse:
    viewer = get_viewer(request)
    if viewer is None:
        return login_redirect(request)
    if not viewer["is_boss"] or not csrf_is_valid(request, csrf_token):
        return redirect("/")
    session, _ = make_session(viewer["id"], boss_mode=True)
    response = redirect("/boss")
    response.set_cookie(
        SESSION_COOKIE,
        session,
        httponly=True,
        samesite="lax",
        secure=os.environ.get("THUNDER_CLAP_COOKIE_SECURE") == "1",
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return response


@app.post("/boss/exit")
def exit_boss_mode(request: Request, csrf_token: str = Form(...)) -> RedirectResponse:
    viewer = get_viewer(request)
    if viewer is None:
        return login_redirect(request)
    if not viewer["is_boss"] or not csrf_is_valid(request, csrf_token):
        return redirect("/")
    session, _ = make_session(viewer["id"], boss_mode=False)
    response = redirect("/")
    response.set_cookie(
        SESSION_COOKIE,
        session,
        httponly=True,
        samesite="lax",
        secure=os.environ.get("THUNDER_CLAP_COOKIE_SECURE") == "1",
        max_age=60 * 60 * 24 * 30,
        path="/",
    )
    return response


@app.get("/boss", response_class=HTMLResponse)
def boss_panel(request: Request) -> Response:
    viewer = active_boss(request)
    if viewer is None:
        return redirect("/")
    with connect() as db:
        users = [
            dict(row)
            for row in db.execute(
                """SELECT id, username, display_name, is_active, is_boss
                   FROM users ORDER BY username COLLATE NOCASE"""
            ).fetchall()
        ]
    return templates.TemplateResponse(
        request=request,
        name="boss.html",
        context=page_context(
            request,
            users=users,
            message=request.query_params.get("message"),
            panel_error=request.query_params.get("error"),
        ),
    )


@app.post("/boss/users/{user_id}/toggle-status")
def toggle_account_status(
    user_id: int,
    request: Request,
    csrf_token: str = Form(...),
) -> RedirectResponse:
    viewer = active_boss(request)
    if viewer is None:
        return login_redirect(request) if get_viewer(request) is None else redirect("/")
    if not csrf_is_valid(request, csrf_token):
        return redirect("/boss?error=Your+session+expired")
    with connect() as db:
        target = db.execute(
            "SELECT id, is_active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if target is None:
            return redirect("/boss?error=That+account+was+not+found")
        new_status = 0 if target["is_active"] else 1
        db.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_status, user_id))
    if user_id == viewer["id"] and not new_status:
        return redirect(
            "/login?error=This+account+has+been+deactivated+by+the+Boss",
            delete_cookie=True,
        )
    return redirect("/boss")


@app.post("/boss/reset")
def reset_website(
    request: Request,
    csrf_token: str = Form(...),
    confirmation: str = Form(""),
) -> RedirectResponse:
    viewer = active_boss(request)
    if viewer is None:
        return login_redirect(request) if get_viewer(request) is None else redirect("/")
    if not csrf_is_valid(request, csrf_token):
        return redirect("/boss?error=Your+session+expired")
    if confirmation != "RESET":
        return redirect("/boss?error=Type+RESET+to+confirm+the+website+reset")
    with connect() as db:
        db.execute("DELETE FROM likes")
        db.execute("DELETE FROM comments")
        db.execute("DELETE FROM posts")
        db.execute("DELETE FROM follows")
        db.execute("DELETE FROM users WHERE is_boss = 0")
        db.execute("UPDATE users SET bio = '' WHERE is_boss = 1")
        db.execute("DELETE FROM sqlite_sequence WHERE name IN ('posts', 'comments')")
    for directory in (UPLOAD_DIR, LEGACY_UPLOAD_DIR):
        if directory.exists():
            for file_path in directory.iterdir():
                if file_path.is_file():
                    file_path.unlink()
    return redirect("/boss?message=Website+reset+complete")


@app.post("/boss/posts/{post_id}/delete")
def boss_delete_post(
    post_id: int,
    request: Request,
    csrf_token: str = Form(...),
) -> RedirectResponse:
    if active_boss(request) is None:
        return login_redirect(request) if get_viewer(request) is None else redirect("/")
    if not csrf_is_valid(request, csrf_token):
        return redirect("/?message=Your+session+expired")
    with connect() as db:
        post = db.execute("SELECT image FROM posts WHERE id = ?", (post_id,)).fetchone()
        if post is not None:
            db.execute("DELETE FROM posts WHERE id = ?", (post_id,))
    if post is not None and post["image"]:
        remove_uploaded_file(post["image"])
    return redirect("/")


@app.post("/boss/comments/{comment_id}/delete")
def boss_delete_comment(
    comment_id: int,
    request: Request,
    csrf_token: str = Form(...),
) -> RedirectResponse:
    if active_boss(request) is None:
        return login_redirect(request) if get_viewer(request) is None else redirect("/")
    if not csrf_is_valid(request, csrf_token):
        return redirect("/?message=Your+session+expired")
    with connect() as db:
        comment = db.execute(
            "SELECT post_id FROM comments WHERE id = ?", (comment_id,)
        ).fetchone()
        if comment is not None:
            db.execute("DELETE FROM comments WHERE id = ?", (comment_id,))
    return redirect(f"/#post-{comment['post_id']}" if comment else "/")


@app.post("/posts/{post_id}/like")
def toggle_like(
    post_id: int, request: Request, csrf_token: str = Form(...)
) -> RedirectResponse:
    viewer = get_viewer(request)
    if viewer is None:
        return login_redirect(request)
    if not csrf_is_valid(request, csrf_token):
        return redirect("/?message=Your+session+expired.+Please+try+again.")
    with connect() as db:
        exists = db.execute(
            """SELECT 1 FROM posts JOIN users ON users.id = posts.user_id
               WHERE posts.id = ? AND users.is_active = 1""",
            (post_id,),
        ).fetchone()
        if exists:
            liked = db.execute(
                "SELECT 1 FROM likes WHERE post_id = ? AND user_id = ?",
                (post_id, viewer["id"]),
            ).fetchone()
            if liked:
                db.execute("DELETE FROM likes WHERE post_id = ? AND user_id = ?", (post_id, viewer["id"]))
            else:
                db.execute("INSERT INTO likes (post_id, user_id) VALUES (?, ?)", (post_id, viewer["id"]))
    return redirect(f"/#post-{post_id}")


@app.post("/posts/{post_id}/comments")
def add_comment(
    post_id: int,
    request: Request,
    body: str = Form(...),
    csrf_token: str = Form(...),
) -> RedirectResponse:
    viewer = get_viewer(request)
    if viewer is None:
        return login_redirect(request)
    if not csrf_is_valid(request, csrf_token):
        return redirect("/?message=Your+session+expired.+Please+try+again.")
    body = body.strip()
    if not body or len(body) > 500:
        return redirect(f"/#post-{post_id}")
    with connect() as db:
        if db.execute(
            """SELECT 1 FROM posts JOIN users ON users.id = posts.user_id
               WHERE posts.id = ? AND users.is_active = 1""",
            (post_id,),
        ).fetchone():
            db.execute(
                "INSERT INTO comments (post_id, user_id, body) VALUES (?, ?, ?)",
                (post_id, viewer["id"], body),
            )
    return redirect(f"/#post-{post_id}")


@app.get("/discover", response_class=HTMLResponse)
def discover(request: Request, q: str = "") -> HTMLResponse:
    viewer = get_viewer(request)
    if viewer is None:
        return login_redirect(request)
    query = q.strip()
    with connect() as db:
        people = db.execute(
            """SELECT users.id, users.username, users.display_name, users.bio, users.is_boss,
                      EXISTS(SELECT 1 FROM follows WHERE follows.followed_id = users.id
                             AND follows.follower_id = ?) AS following
               FROM users WHERE users.id != ? AND users.is_active = 1
                 AND (? = '' OR username LIKE ? OR display_name LIKE ?)
               ORDER BY users.username LIMIT 50""",
            (viewer["id"], viewer["id"], query, f"%{query}%", f"%{query}%"),
        ).fetchall()
    return templates.TemplateResponse(
        request=request,
        name="discover.html",
        context=page_context(request, people=people, query=query),
    )


@app.post("/users/{user_id}/follow")
def toggle_follow(
    user_id: int, request: Request, csrf_token: str = Form(...)
) -> RedirectResponse:
    viewer = get_viewer(request)
    if viewer is None:
        return login_redirect(request)
    if not csrf_is_valid(request, csrf_token) or user_id == viewer["id"]:
        return redirect("/discover")
    with connect() as db:
        if db.execute(
            "SELECT 1 FROM users WHERE id = ? AND is_active = 1", (user_id,)
        ).fetchone():
            followed = db.execute(
                "SELECT 1 FROM follows WHERE follower_id = ? AND followed_id = ?",
                (viewer["id"], user_id),
            ).fetchone()
            if followed:
                db.execute("DELETE FROM follows WHERE follower_id = ? AND followed_id = ?", (viewer["id"], user_id))
            else:
                db.execute(
                    "INSERT INTO follows (follower_id, followed_id) VALUES (?, ?)",
                    (viewer["id"], user_id),
                )
    return redirect("/discover")


@app.get("/users/{username}", response_class=HTMLResponse)
def profile(request: Request, username: str) -> HTMLResponse:
    viewer = get_viewer(request)
    with connect() as db:
        user = db.execute(
            """SELECT id, username, display_name, bio, is_active, is_boss,
                      (SELECT COUNT(*) FROM posts WHERE posts.user_id = users.id
                         AND users.is_active = 1) AS post_count,
                      (SELECT COUNT(*) FROM follows WHERE follows.followed_id = users.id) AS follower_count,
                      (SELECT COUNT(*) FROM follows WHERE follows.follower_id = users.id) AS following_count,
                      EXISTS(SELECT 1 FROM follows WHERE follows.follower_id = ?
                             AND follows.followed_id = users.id) AS followed
               FROM users WHERE username = ?""",
            (viewer["id"] if viewer else -1, username.lower()),
        ).fetchone()
    if user is None:
        return redirect("/?message=That+profile+couldn%27t+be+found.")
    posts = load_posts(viewer["id"] if viewer else None, user_id=user["id"])
    return templates.TemplateResponse(
        request=request,
        name="profile.html",
        context=page_context(request, profile=user, posts=posts),
    )
