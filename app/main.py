import os
import time
import psycopg
import redis
from fastapi import FastAPI
from fastapi.responses import JSONResponse

app = FastAPI()

DATABASE_URL = os.getenv("DATABASE_URL")
cache = redis.Redis(
    host=os.getenv("REDIS_HOST"),
    port=int(os.getenv("REDIS_PORT")),
    socket_connect_timeout=1,
    socket_timeout=1,
)


def database_is_up():
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception as error:
        print(f"ERROR: cannot connect to database: {error}", flush=True)
        return False


def cache_is_up():
    try:
        cache.ping()
        return True
    except Exception:
        return False


def load_page_data():
    try:
        if cache.get("page_data"):
            return "cache (fast)"
        time.sleep(3)
        cache.set("page_data", "ready")
        return "database (slow, first time)"
    except Exception as error:
        print(f"WARNING: cache unavailable, using slow path: {error}", flush=True)
        time.sleep(3)
        return "database (slow, cache is down)"


@app.get("/")
def home():
    if not database_is_up():
        return JSONResponse(status_code=500, content={"error": "Internal server error"})
    source = load_page_data()
    return {"message": "Hello from the app", "database": "connected", "served_from": source}


@app.get("/health")
def health():
    db_ok = database_is_up()
    cache_ok = cache_is_up()
    status = "ok" if (db_ok and cache_ok) else "degraded"
    code = 200 if db_ok else 503
    return JSONResponse(
        status_code=code,
        content={"status": status, "database": "up" if db_ok else "down", "cache": "up" if cache_ok else "down"},
    )