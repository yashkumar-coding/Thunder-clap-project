# Thunder Clap

Thunder Clap is a small, self-hosted photo-sharing app for posting moments and connecting with people. It uses FastAPI, SQLite, and server-rendered Jinja templates.

## Run locally

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:THUNDER_CLAP_SECRET = "replace-this-with-a-long-random-secret"
$env:THUNDER_CLAP_BOSS_PASSWORD = "choose-a-private-boss-password"
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

Open http://127.0.0.1:8000 and create an account. The app creates `thunder_clap.db` and `uploads/` automatically. Older image uploads in `static/uploads/` remain available.

## Included

- Account registration, login, logout, and signed HTTP-only session cookies
- Photo feed with image uploads, captions, likes, and comments
- User profiles, people search, and following
- SQLite persistence and responsive layouts for mobile and desktop
- Image, video, audio, document, archive, and unknown-file uploads up to 50 MB
- Optional HTTP/HTTPS link previews and links in captions

Set `THUNDER_CLAP_SECRET` to a stable random value before deploying; the generated fallback is only suitable for local development. For HTTPS deployments, also set `THUNDER_CLAP_COOKIE_SECURE=1` so browsers only send the session cookie over HTTPS.

Boss Mode is activated with the password in `THUNDER_CLAP_BOSS_PASSWORD`. Configure the requested password in your local process environment or a secret manager; never put it in source control. Boss accounts can delete posts/comments, deactivate/reactivate accounts, and reset posts, uploads, follows, and regular accounts from the protected control panel.

Creator name, tagline, optional handle, social URL, and contact note are configured together in `CREATOR_INFO` in `main.py`.
