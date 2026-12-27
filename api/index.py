import json
import os
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel

app = FastAPI(title="CHX Music API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

# टेस्टिंग के लिए fallback; काम होते ही Google Cloud में key rotate/revoke कर दें।
DEFAULT_YT_API_KEY = "AIzaSyDkiU1gEV-xirnhjUlIiGo1Ms3koYFjoLU"
DEFAULT_AUTH_EMAIL = "chxfirebase@gmail.com"
DEFAULT_AUTH_PASSWORD = "CHXARYAN"

YT_API_KEY = (os.getenv("YT_API_KEY") or DEFAULT_YT_API_KEY).strip()
AUTH_EMAIL = (os.getenv("APP_LOGIN_EMAIL") or DEFAULT_AUTH_EMAIL).strip()
AUTH_PASSWORD = (os.getenv("APP_LOGIN_PASSWORD") or DEFAULT_AUTH_PASSWORD).strip()

ROOT_DIR = Path(__file__).resolve().parent.parent


class LoginPayload(BaseModel):
    email: str
    password: str


@app.get("/health")
def health():
    return {
        "ok": True,
        "service": "chx-music-api",
        "has_yt_api_key": bool(YT_API_KEY),
        "index_exists": (ROOT_DIR / "index.html").exists(),
    }


@app.get("/")
def serve_app():
    index_file = ROOT_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file, media_type="text/html")
    return JSONResponse(status_code=404, content={"error": "index.html not found"})


@app.post("/login")
def login(payload: LoginPayload):
    if payload.email.strip() == AUTH_EMAIL and payload.password == AUTH_PASSWORD:
        return {"ok": True, "token": "chx-session-ok"}
    return JSONResponse(status_code=401, content={"ok": False, "error": "Invalid credentials"})


@app.get("/search")
def search_videos(
    q: str = Query(..., min_length=1),
    max_results: int = Query(16, ge=1, le=30),
):
    if not YT_API_KEY:
        return JSONResponse(
            status_code=500,
            content={"error": "YT_API_KEY environment variable is missing", "items": []},
        )

    params = urllib.parse.urlencode(
        {
            "part": "snippet",
            "q": q,
            "type": "video",
            "maxResults": max_results,
            "key": YT_API_KEY,
        }
    )
    url = f"https://www.googleapis.com/youtube/v3/search?{params}"

    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CHX-Music-API/2.0"})
        with urllib.request.urlopen(req, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))

        items = []
        for entry in data.get("items", []):
            vid = (entry.get("id") or {}).get("videoId")
            snippet = entry.get("snippet") or {}
            if not vid:
                continue

            thumbs = snippet.get("thumbnails") or {}
            thumb_url = (
                (thumbs.get("high") or {}).get("url")
                or (thumbs.get("medium") or {}).get("url")
                or (thumbs.get("default") or {}).get("url")
                or f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"
            )

            items.append(
                {
                    "id": vid,
                    "title": snippet.get("title", ""),
                    "description": snippet.get("description", ""),
                    "artist": snippet.get("channelTitle", ""),
                    "published_at": snippet.get("publishedAt", ""),
                    "art": thumb_url,
                    "watch_url": f"https://www.youtube.com/watch?v={vid}",
                    "stream_api": f"/stream?video_id={vid}",
                }
            )

        return {"query": q, "count": len(items), "items": items}

    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="ignore")
        return JSONResponse(
            status_code=e.code,
            content={"error": "YouTube API error", "details": err_body, "items": []},
        )
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e), "items": []})


@app.get("/stream")
def get_stream(video_id: str = Query(..., min_length=3)):
    watch_url = f"https://www.youtube.com/watch?v={video_id}"
    return JSONResponse(
        status_code=503,
        content={
            "error": "Direct audio stream unavailable on Vercel serverless; use embed fallback",
            "id": video_id,
            "watch_url": watch_url,
            "embed_url": f"https://www.youtube.com/embed/{video_id}",
            "stream_url": None,
        },
    )


@app.get("/{full_path:path}")
def spa_fallback(full_path: str):
    index_file = ROOT_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file, media_type="text/html")
    return JSONResponse(status_code=404, content={"error": "Not found"})
