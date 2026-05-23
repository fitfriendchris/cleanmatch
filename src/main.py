"""
CleanMatch Marketplace API — Production Ready v2.1

A lead marketplace connecting homeowners with local maid/cleaning services.
Run:  uvicorn src.main:app --host 0.0.0.0 --port 8000
"""
import os
import sys
import time
import uuid
import hashlib
import datetime as dt
import logging
import re
import sqlite3
from contextlib import contextmanager, asynccontextmanager
from typing import Optional, List, Dict, Any, Callable
from collections import defaultdict

from fastapi import FastAPI, HTTPException, Header, Form, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, validator
import uvicorn

# ── Optional Stripe ──────────────────────────────────────
try:
    import stripe
    has_stripe = True
except ImportError:
    stripe = None
    has_stripe = False

# ── Logging ──────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("cleanmatch")

# ── Config ───────────────────────────────────────────────
class Config:
    DB_PATH = os.environ.get(
        "DB_PATH",
        os.path.expanduser("~/Documents/Claude/Projects/maid-lead-marketplace/data/marketplace.db"),
    )
    STRIPE_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
    FEE_PER_LEAD = float(os.environ.get("FEE_PER_LEAD", "25.00"))
    PORT = int(os.environ.get("PORT", "8000"))
    HOST = os.environ.get("HOST", "0.0.0.0")
    DEBUG = os.environ.get("DEBUG", "false").lower() == "true"
    _origins = os.environ.get("ALLOWED_ORIGINS", "").strip()
    ALLOWED_ORIGINS = [o.strip() for o in _origins.split(",") if o.strip()] or ["*"]
    DEMO_API_KEY = os.environ.get("DEMO_API_KEY", "pk_test_demo_partner_123456789012")
    RATE_WINDOW = int(os.environ.get("RATE_LIMIT_WINDOW", "60"))
    RATE_MAX = int(os.environ.get("RATE_LIMIT_MAX", "100"))

if has_stripe and Config.STRIPE_KEY.startswith("sk_"):
    stripe.api_key = Config.STRIPE_KEY
    logger.info("Stripe initialized")

# ── Rate-limiting storage ──────────────────────────────
_request_counts: Dict[str, List[float]] = defaultdict(list)

# ── Lifespan ─────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("CleanMatch API starting — v2.1")
    try:
        init_db()
        logger.info("Database initialized")
    except Exception:
        logger.exception("DB init failed")
        raise
    yield
    logger.info("CleanMatch API shutting down")

app = FastAPI(title="CleanMatch Marketplace API", version="2.1", lifespan=lifespan)

# ── CORS ─────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=Config.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

# ── Middleware: rate limit + security headers ────────────
@app.middleware("http")
async def security_middleware(request: Request, call_next: Callable):
    client_ip = request.client.host if request.client else "unknown"
    now = time.time()

    # Rate limit
    _request_counts[client_ip] = [
        t for t in _request_counts[client_ip] if now - t < Config.RATE_WINDOW
    ]
    if len(_request_counts[client_ip]) >= Config.RATE_MAX:
        logger.warning(f"RATE LIMIT: {client_ip} on {request.url.path}")
        return JSONResponse(
            {"error": "Rate limit exceeded. Please slow down."},
            status_code=429,
            headers={"Retry-After": str(Config.RATE_WINDOW)},
        )
    _request_counts[client_ip].append(now)

    # Process request
    try:
        response = await call_next(request)
    except Exception:
        logger.exception(f"Unhandled error on {request.method} {request.url.path}")
        response = JSONResponse(
            {"error": "Internal server error", "request_id": str(uuid.uuid4())[:8]},
            status_code=500,
        )

    # Security headers
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if not Config.DEBUG:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

# ── Exception handlers ───────────────────────────────────
@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    logger.warning(f"Validation error on {request.url.path}: {exc.errors()}")
    return JSONResponse(
        {"error": "Invalid request data", "details": exc.errors()},
        status_code=422,
    )

@app.exception_handler(HTTPException)
async def http_handler(request: Request, exc: HTTPException):
    logger.warning(f"HTTP {exc.status_code} on {request.url.path}: {exc.detail}")
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

@app.exception_handler(Exception)
async def generic_handler(request: Request, exc: Exception):
    logger.exception(f"Unhandled exception on {request.url.path}")
    return JSONResponse(
        {"error": "Internal server error", "request_id": str(uuid.uuid4())[:8]},
        status_code=500,
    )

# ── Database ─────────────────────────────────────────────
@contextmanager
def get_db():
    os.makedirs(os.path.dirname(Config.DB_PATH), exist_ok=True)
    conn = sqlite3.connect(
        Config.DB_PATH, check_same_thread=False, detect_types=sqlite3.PARSE_DECLTYPES
    )
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

def init_db():
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    if not os.path.exists(schema_path):
        raise RuntimeError(f"Schema file not found: {schema_path}")
    with get_db() as db:
        with open(schema_path) as f:
            db.executescript(f.read())

        cur = db.execute("SELECT count(*) FROM partners")
        if cur.fetchone()[0] == 0:
            demo_id = str(uuid.uuid4())
            api_key = Config.DEMO_API_KEY
            db.execute(
                """
                INSERT INTO partners (id, name, email, phone, city, state, zip, status, api_key,
                    flat_rate_1bed, flat_rate_2bed, flat_rate_3bed, flat_rate_4bed, flat_rate_5bed,
                    deep_clean_multiplier, move_clean_multiplier, recurring_discount_percent,
                    rating, review_count, fee_per_lead, webhook_url)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    demo_id, "Sparkle Maid Co", "demo@sparklemaid.test", "+1-555-0100",
                    "Houston", "TX", "77001", "active", api_key,
                    95.0, 125.0, 155.0, 185.0, 225.0,
                    1.5, 2.0, 15,
                    4.8, 120, 25.0, "",
                ),
            )
            logger.info(f"Seeded demo partner: {demo_id}")

# ── Validation helpers ───────────────────────────────────
PHONE_RE = re.compile(r"^[\d\s\-\+\(\)]+$")
EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")


def validate_phone(phone: str) -> str:
    if not phone or len(phone) < 7:
        raise ValueError("Phone number must be at least 7 digits")
    if not PHONE_RE.match(phone):
        raise ValueError("Phone number contains invalid characters")
    return phone.strip()


def validate_email(email: str) -> str:
    if not email or "@" not in email:
        raise ValueError("Invalid email address")
    if not EMAIL_RE.match(email):
        raise ValueError("Invalid email format")
    return email.strip().lower()


def validate_zip(zip_code: str) -> str:
    z = zip_code.strip()
    if len(z) < 4:
        raise ValueError("ZIP code must be at least 4 characters")
    return z

# ── Models ───────────────────────────────────────────────
class QuoteIn(BaseModel):
    zip: str
    service_type: str
    bedrooms: int = 1
    bathrooms: int = 1
    name: str
    phone: str
    email: str

    @validator("phone")
    def phone_valid(cls, v):
        return validate_phone(v)

    @validator("email")
    def email_valid(cls, v):
        return validate_email(v)

    @validator("zip")
    def zip_valid(cls, v):
        return validate_zip(v)


class BookIn(BaseModel):
    lead_id: str
    partner_id: str


class CaptureIn(BaseModel):
    lead_id: str
    partner_api_key: str
    action: str
    notes: Optional[str] = ""


class PartnerCreate(BaseModel):
    name: str
    email: str
    phone: str
    city: str
    state: str
    zip: str
    fee_per_lead: float = 25.0

    @validator("email")
    def email_valid(cls, v):
        return validate_email(v)


class ReplyIn(BaseModel):
    from_name: str
    from_email: str
    subject: str
    body: str
    thread_id: Optional[str] = None


class JobBooking(BaseModel):
    bedrooms: int = 1
    bathrooms: int = 1
    service_type: str
    zip: str
    name: str
    phone: str
    email: str
    address: Optional[str] = ""
    pref_date: Optional[str] = ""
    notes: Optional[str] = ""
    utm: Optional[str] = ""
    source: Optional[str] = "customer_booking"

    @validator("phone")
    def phone_valid(cls, v):
        return validate_phone(v)

    @validator("email")
    def email_valid(cls, v):
        return validate_email(v)

    @validator("zip")
    def zip_valid(cls, v):
        return validate_zip(v)


class JobDispatchAction(BaseModel):
    job_id: str
    action: str
    partner_id: Optional[str] = None
    reason: Optional[str] = ""


class PartnerApply(BaseModel):
    first_name: str
    last_name: str
    phone: str
    email: str
    city: Optional[str] = "Houston"
    zip: str
    experience_years: Optional[str] = ""
    team_size: Optional[str] = ""
    availability: Optional[str] = ""
    note: Optional[str] = ""
    source: Optional[str] = "partner_apply"

    @validator("phone")
    def phone_valid(cls, v):
        return validate_phone(v)

    @validator("email")
    def email_valid(cls, v):
        return validate_email(v)


class DispatchResponse(BaseModel):
    partner_id: str
    action: str
    job_id: Optional[str] = None  # Optional: backend auto-finds latest dispatched job

# ── Pricing matrices ─────────────────────────────────────
# Customer prices synced with landing page JS (marketing/quoted prices)
CUSTOMER_PRICE = {
    "recurring": {1: 67, 2: 79, 3: 89, 4: 109, 5: 129},
    "deep": {1: 99, 2: 119, 3: 149, 4: 189, 5: 229},
    "once": {1: 89, 2: 109, 3: 129, 4: 159, 5: 189},
    "move": {1: 149, 2: 169, 3: 199, 4: 249, 5: 299},
}

# Partner payouts ~60-72% of customer price (healthy margin)
PARTNER_COST = {
    "recurring": {1: 45, 2: 52, 3: 58, 4: 70, 5: 82},
    "deep": {1: 62, 2: 74, 3: 94, 4: 118, 5: 142},
    "once": {1: 55, 2: 68, 3: 80, 4: 98, 5: 115},
    "move": {1: 105, 2: 118, 3: 138, 4: 172, 5: 205},
}


def compute_price(service_type: str, bedrooms: int):
    beds = min(max(bedrooms, 1), 5)
    return {
        "customer": CUSTOMER_PRICE.get(service_type, CUSTOMER_PRICE["once"]).get(beds, 99),
        "partner": PARTNER_COST.get(service_type, PARTNER_COST["once"]).get(beds, 72),
    }


def est_price(bedrooms, service_type, p):
    bed = min(max(bedrooms, 1), 5)
    base = float(p[f"flat_rate_{bed}bed"])
    m = {
        "deep": float(p["deep_clean_multiplier"]),
        "move": float(p["move_clean_multiplier"]),
    }
    if service_type in m:
        base *= m[service_type]
    elif service_type == "recurring":
        base *= 1 - int(p["recurring_discount_percent"]) / 100
    return round(base, 2)


def score_partner(p, est):
    return round(
        (float(p["rating"]) * 20)
        + (int(p["review_count"]) * 0.01)
        - max(0, est - 100) * 0.3,
        2,
    )

# ── Auth helpers ─────────────────────────────────────────
def get_partner_by_api_key(db, api_key: str):
    if not api_key or api_key == "null":
        return None
    return db.execute("SELECT * FROM partners WHERE api_key = ?", (api_key,)).fetchone()


def get_partner_by_id(db, partner_id: str):
    if not partner_id:
        return None
    return db.execute("SELECT * FROM partners WHERE id = ?", (partner_id,)).fetchone()


def require_partner(db, x_api_key: Optional[str] = None, partner_id: Optional[str] = None):
    """Authenticate partner by API key (preferred) or partner_id (fallback for demo)."""
    partner = None
    if x_api_key and x_api_key != "null":
        partner = get_partner_by_api_key(db, x_api_key)
    elif partner_id:
        partner = get_partner_by_id(db, partner_id)
    if not partner:
        raise HTTPException(status_code=403, detail="Invalid credentials")
    return partner

# ═════════════════════════════════════════════════════════
# ═ API ROUTES                                            ═
# ═════════════════════════════════════════════════════════

@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "version": "2.1",
        "stripe_active": has_stripe and bool(stripe.api_key),
        "db_path": Config.DB_PATH,
    }

# ── Customer booking v2 ──────────────────────────────────
@app.post("/api/booking")
def create_booking(b: JobBooking):
    prices = compute_price(b.service_type, b.bedrooms)
    job_id = str(uuid.uuid4())
    now = dt.datetime.utcnow()

    utm_source = utm_medium = utm_campaign = ""
    if b.utm:
        try:
            parts = dict(x.split("=") for x in b.utm.split("&") if "=" in x)
            utm_source = parts.get("utm_source", "")
            utm_medium = parts.get("utm_medium", "")
            utm_campaign = parts.get("utm_campaign", "")
        except Exception:
            pass

    with get_db() as db:
        db.execute(
            """
            INSERT INTO jobs (id, customer_name, customer_phone, customer_email, address, zip, city,
                service_type, bedrooms, bathrooms, notes, pref_date, status,
                customer_price, partner_cost, created_at,
                utm_source, utm_medium, utm_campaign)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                job_id, b.name, b.phone, b.email, b.address, b.zip, "Houston",
                b.service_type, b.bedrooms, b.bathrooms, b.notes,
                b.pref_date or now.strftime("%Y-%m-%d %H:%M:%S"),
                "pending",
                prices["customer"], prices["partner"], now,
                utm_source, utm_medium, utm_campaign,
            ),
        )
    logger.info(f"Booking created: {job_id}")
    return {
        "success": True,
        "job_id": job_id,
        "price": prices["customer"],
        "partner_payout": prices["partner"],
        "margin": prices["customer"] - prices["partner"],
        "status": "pending",
        "message": "Booking received! We're matching you with a top cleaner now.",
    }


@app.get("/api/booking/{job_id}")
def get_booking(job_id: str):
    with get_db() as db:
        row = db.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Job not found")
        r = {k: row[k] for k in row.keys()}
        r["margin"] = round((r["customer_price"] or 0) - (r["partner_cost"] or 0), 2)
        return r


@app.post("/api/dispatch")
def dispatch_job(d: JobDispatchAction):
    with get_db() as db:
        job = db.execute("SELECT * FROM jobs WHERE id = ?", (d.job_id,)).fetchone()
        if not job:
            raise HTTPException(status_code=404, detail="Job not found")

        if job["status"] in ("completed", "cancelled"):
            raise HTTPException(status_code=400, detail=f"Job already {job['status']}")

        if job["status"] == "dispatched" and d.action == "dispatch":
            # Already dispatched — return current state without error
            return {
                "success": True,
                "job_id": d.job_id,
                "status": "dispatched",
                "partner_id": job["assigned_partner_id"],
            }

        now = dt.datetime.utcnow()

        if d.action == "dispatch":
            partner_id = d.partner_id
            partner_name = None
            partner_phone = None

            if not partner_id:
                match = db.execute(
                    """
                    SELECT * FROM partners WHERE status='active' AND zip=?
                    AND id NOT IN (
                        SELECT partner_id FROM dispatch_log
                        WHERE job_id = ? AND status = 'rejected'
                    )
                    ORDER BY rating DESC LIMIT 1
                    """,
                    (job["zip"], d.job_id),
                ).fetchone()
                if not match:
                    match = db.execute(
                        """
                        SELECT * FROM partners WHERE status='active'
                        AND id NOT IN (
                            SELECT partner_id FROM dispatch_log
                            WHERE job_id = ? AND status = 'rejected'
                        )
                        ORDER BY rating DESC LIMIT 1
                        """,
                        (d.job_id,),
                    ).fetchone()
                if not match:
                    raise HTTPException(
                        status_code=404, detail="No available partner to dispatch to"
                    )
                partner_id = match["id"]
                partner_name = match["name"]
                partner_phone = match["phone"]
            else:
                p = db.execute("SELECT * FROM partners WHERE id = ?", (partner_id,)).fetchone()
                if p:
                    partner_name = p["name"]
                    partner_phone = p["phone"]

            db.execute(
                """
                UPDATE jobs SET assigned_partner_id=?, status='dispatched', dispatched_at=?
                WHERE id=?
                """,
                (partner_id, now, d.job_id),
            )
            db.execute(
                """
                INSERT INTO dispatch_log (job_id, partner_id, channel, status, created_at)
                VALUES (?,?,?,?,?)
                """,
                (d.job_id, partner_id, "sms", "sent", now),
            )
            logger.info(f"Job {d.job_id} dispatched to partner {partner_id}")
            return {
                "success": True,
                "job_id": d.job_id,
                "partner_id": partner_id,
                "partner_name": partner_name,
                "partner_phone": partner_phone,
                "status": "dispatched",
                "message": f"Dispatched to {partner_name}. Awaiting acceptance.",
            }

        elif d.action == "cancel":
            db.execute(
                """
                UPDATE jobs SET status='cancelled', cancelled_at=?, cancel_reason=?
                WHERE id=?
                """,
                (now, d.reason or "admin_cancel", d.job_id),
            )
            logger.info(f"Job {d.job_id} cancelled")
            return {"success": True, "job_id": d.job_id, "status": "cancelled"}

        elif d.action == "complete":
            db.execute(
                "UPDATE jobs SET status='completed', completed_at=? WHERE id=?",
                (now, d.job_id),
            )
            margin = (job["customer_price"] or 0) - (job["partner_cost"] or 0)
            logger.info(f"Job {d.job_id} completed, margin=${margin}")
            return {
                "success": True,
                "job_id": d.job_id,
                "status": "completed",
                "revenue": job["customer_price"],
                "cost": job["partner_cost"],
                "margin": margin,
            }

        elif d.action == "no_show":
            db.execute(
                "UPDATE jobs SET status='no-show', cancelled_at=? WHERE id=?",
                (now, d.job_id),
            )
            logger.info(f"Job {d.job_id} marked no-show")
            return {"success": True, "job_id": d.job_id, "status": "no-show"}

        raise HTTPException(
            status_code=400, detail="Action must be dispatch, cancel, complete, or no_show"
        )


@app.post("/api/dispatch/respond")
def partner_dispatch_response(resp: DispatchResponse):
    """Partner accepts, rejects, or completes a dispatched job."""
    if resp.action not in ("accept", "reject", "complete"):
        raise HTTPException(status_code=400, detail="Action must be accept, reject, or complete")

    with get_db() as db:
        partner = get_partner_by_id(db, resp.partner_id)
        if not partner:
            raise HTTPException(status_code=404, detail="Partner not found")

        if resp.job_id:
            job = db.execute(
                "SELECT * FROM jobs WHERE id = ? AND assigned_partner_id = ?",
                (resp.job_id, resp.partner_id),
            ).fetchone()
            if not job:
                raise HTTPException(status_code=404, detail="Job not found or not assigned to this partner")
        else:
            job = db.execute(
                """
                SELECT * FROM jobs
                WHERE assigned_partner_id = ? AND status IN ('dispatched', 'accepted')
                ORDER BY dispatched_at DESC LIMIT 1
                """,
                (resp.partner_id,),
            ).fetchone()
            if not job:
                raise HTTPException(status_code=404, detail="No pending dispatched job found")

        now = dt.datetime.utcnow()

        if resp.action == "accept":
            db.execute(
                "UPDATE jobs SET status='accepted', accepted_at=? WHERE id=?",
                (now, job["id"]),
            )
            # Update the most recent dispatch log entry via subquery (valid SQLite)
            db.execute(
                """
                UPDATE dispatch_log SET status='accepted', response='accepted', response_at=?
                WHERE job_id = ? AND partner_id = ?
                AND id = (
                    SELECT id FROM dispatch_log
                    WHERE job_id = ? AND partner_id = ?
                    ORDER BY created_at DESC LIMIT 1
                )
                """,
                (now, job["id"], resp.partner_id, job["id"], resp.partner_id),
            )
            logger.info(f"Job {job['id']} accepted by partner {resp.partner_id}")
            return {
                "success": True,
                "job_id": job["id"],
                "status": "accepted",
                "customer_name": job["customer_name"],
                "address": job["address"],
                "service_type": job["service_type"],
                "pref_date": job["pref_date"],
                "partner_payout": job["partner_cost"],
                "notes": job["notes"],
                "message": "Job accepted! Contact customer to confirm exact arrival time.",
            }

        elif resp.action == "reject":
            db.execute(
                "UPDATE jobs SET status='pending', assigned_partner_id=NULL WHERE id=?",
                (job["id"],),
            )
            db.execute(
                """
                UPDATE dispatch_log SET status='rejected', response='rejected', response_at=?
                WHERE job_id = ? AND partner_id = ?
                AND id = (
                    SELECT id FROM dispatch_log
                    WHERE job_id = ? AND partner_id = ?
                    ORDER BY created_at DESC LIMIT 1
                )
                """,
                (now, job["id"], resp.partner_id, job["id"], resp.partner_id),
            )
            logger.info(f"Job {job['id']} rejected by partner {resp.partner_id}")
            return {
                "success": True,
                "job_id": job["id"],
                "status": "pending",
                "message": "Job rejected. Redispatching...",
            }

        elif resp.action == "complete":
            if job["status"] not in ("accepted", "dispatched"):
                raise HTTPException(status_code=400, detail=f"Job must be accepted or dispatched to complete (current: {job['status']})")
            db.execute(
                "UPDATE jobs SET status='completed', completed_at=? WHERE id=?",
                (now, job["id"]),
            )
            db.execute(
                """
                UPDATE dispatch_log SET status='completed', response='completed', response_at=?
                WHERE job_id = ? AND partner_id = ?
                AND id = (
                    SELECT id FROM dispatch_log
                    WHERE job_id = ? AND partner_id = ?
                    ORDER BY created_at DESC LIMIT 1
                )
                """,
                (now, job["id"], resp.partner_id, job["id"], resp.partner_id),
            )
            logger.info(f"Job {job['id']} completed by partner {resp.partner_id}")
            return {
                "success": True,
                "job_id": job["id"],
                "status": "completed",
                "message": "Job marked complete. Great work!",
            }

        else:
            raise HTTPException(status_code=400, detail="Action must be accept, reject, or complete")


@app.post("/api/partner/apply")
def partner_apply(p: PartnerApply):
    app_id = str(uuid.uuid4())
    with get_db() as db:
        db.execute(
            """
            INSERT INTO partner_applications (id, first_name, last_name, phone, email, city, zip,
                experience_years, team_size, availability, note, status, source, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                app_id, p.first_name, p.last_name, p.phone, p.email, p.city, p.zip,
                p.experience_years, p.team_size, p.availability, p.note, "new",
                p.source, dt.datetime.utcnow(),
            ),
        )
    logger.info(f"Partner application received: {app_id}")
    return {
        "success": True,
        "application_id": app_id,
        "status": "new",
        "message": "Application submitted! We'll text you within 24 hours.",
    }

# ── Margin Dashboard ─────────────────────────────────────
@app.get("/api/margin/summary")
def margin_summary(days: int = 30):
    if days < 1 or days > 365:
        raise HTTPException(status_code=400, detail="days must be between 1 and 365")

    with get_db() as db:
        row = db.execute(
            """
            SELECT 
                COUNT(*) as total_jobs,
                COALESCE(SUM(customer_price), 0) as revenue,
                COALESCE(SUM(partner_cost), 0) as costs,
                COALESCE(SUM(customer_price - partner_cost), 0) as margin,
                COALESCE(SUM(CASE WHEN status='cancelled' THEN 1 ELSE 0 END), 0) as cancelled,
                COALESCE(SUM(CASE WHEN status='completed' THEN 1 ELSE 0 END), 0) as completed,
                COALESCE(SUM(CASE WHEN status='pending' THEN 1 ELSE 0 END), 0) as pending
            FROM jobs
            WHERE created_at >= date('now', ?)
            """,
            (f"-{days} days",),
        ).fetchone()

        total = max(row["total_jobs"], 1)
        margin_pct = round(
            ((row["margin"] or 0) / max(row["revenue"] or 1, 1)) * 100, 1
        )

        daily_rows = db.execute(
            """
            SELECT date(created_at) as day,
                COUNT(*) as jobs,
                COALESCE(SUM(customer_price), 0) as revenue,
                COALESCE(SUM(partner_cost), 0) as costs,
                COALESCE(SUM(customer_price - partner_cost), 0) as margin
            FROM jobs
            WHERE created_at >= date('now', ?)
            GROUP BY date(created_at)
            ORDER BY day DESC
            """,
            (f"-{days} days",),
        ).fetchall()

        return {
            "period_days": days,
            "summary": {
                "jobs": row["total_jobs"],
                "completed": row["completed"],
                "pending": row["pending"],
                "cancelled": row["cancelled"],
                "revenue": round(row["revenue"] or 0, 2),
                "partner_costs": round(row["costs"] or 0, 2),
                "margin": round(row["margin"] or 0, 2),
                "margin_percent": margin_pct,
                "avg_revenue_per_job": round((row["revenue"] or 0) / total, 2),
            },
            "daily": [{k: r[k] for k in r.keys()} for r in daily_rows],
        }


@app.get("/api/admin/jobs")
def admin_jobs(
    status: Optional[str] = None,
    zip: Optional[str] = None,
    limit: int = 100,
):
    if limit < 1 or limit > 1000:
        raise HTTPException(status_code=400, detail="limit must be 1-1000")

    with get_db() as db:
        sql = """
            SELECT j.*, p.name as partner_name
            FROM jobs j LEFT JOIN partners p ON j.assigned_partner_id = p.id
        """
        params = []
        where = []
        if status:
            where.append("j.status = ?")
            params.append(status)
        if zip:
            where.append("j.zip = ?")
            params.append(zip)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY j.created_at DESC LIMIT ?"
        params.append(limit)

        rows = db.execute(sql, params).fetchall()
        out = []
        for r in rows:
            d = {k: r[k] for k in r.keys()}
            d["margin"] = round((r["customer_price"] or 0) - (r["partner_cost"] or 0), 2)
            out.append(d)
        return {"count": len(out), "jobs": out}


@app.get("/api/admin/partner_applications")
def admin_partner_apps(status: Optional[str] = None, limit: int = 100):
    if limit < 1 or limit > 1000:
        raise HTTPException(status_code=400, detail="limit must be 1-1000")

    with get_db() as db:
        sql = "SELECT * FROM partner_applications"
        params = []
        if status:
            sql += " WHERE status = ?"
            params.append(status)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        rows = db.execute(sql, params).fetchall()
        return [{k: r[k] for k in r.keys()} for r in rows]


@app.patch("/api/admin/partner_applications/{app_id}")
def update_app_status(app_id: str, status: str = Form(...)):
    valid = {"new", "approved", "rejected", "onboarding", "active"}
    if status not in valid:
        raise HTTPException(status_code=400, detail=f"status must be one of {valid}")
    with get_db() as db:
        db.execute("UPDATE partner_applications SET status=? WHERE id=?", (status, app_id))
    logger.info(f"Application {app_id} status -> {status}")
    return {"success": True, "application_id": app_id, "new_status": status}

# ── Original lead system ─────────────────────────────────
@app.post("/api/quote")
def create_quote(q: QuoteIn):
    with get_db() as db:
        lead_id = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO leads (id, zip, service_type, bedrooms, bathrooms, name, phone, email, status, created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            (
                lead_id, q.zip, q.service_type, q.bedrooms, q.bathrooms,
                q.name, q.phone, q.email, "new", dt.datetime.utcnow(),
            ),
        )

        rows = db.execute(
            "SELECT * FROM partners WHERE status='active' AND zip=? ORDER BY rating DESC",
            (q.zip,),
        ).fetchall()
        if not rows:
            rows = db.execute(
                "SELECT * FROM partners WHERE status='active' ORDER BY rating DESC LIMIT 5"
            ).fetchall()

        scored = [
            {
                "partner_id": p["id"],
                "name": p["name"],
                "rating": p["rating"],
                "reviews": p["review_count"],
                "est_price": est_price(q.bedrooms, q.service_type, p),
                "score": score_partner(p, est_price(q.bedrooms, q.service_type, p)),
                "city": p["city"],
                "state": p["state"],
                "zip": p["zip"],
            }
            for p in rows
        ]
        scored.sort(key=lambda x: x["score"], reverse=True)
        top3 = scored[:3]

        for m in top3:
            db.execute(
                """INSERT INTO matches (lead_id, partner_id, est_price, score) VALUES (?,?,?,?)""",
                (lead_id, m["partner_id"], m["est_price"], m["score"]),
            )

        db.execute(
            "UPDATE leads SET status=? WHERE id=?",
            ("matched" if top3 else "no-coverage", lead_id),
        )
    logger.info(f"Quote {lead_id}: {len(top3)} matches")
    return {"lead_id": lead_id, "matches": top3, "count": len(top3)}


@app.post("/api/book")
def book_routing(b: BookIn):
    with get_db() as db:
        lead = db.execute("SELECT * FROM leads WHERE id=?", (b.lead_id,)).fetchone()
        partner = db.execute("SELECT * FROM partners WHERE id=?", (b.partner_id,)).fetchone()
        if not lead or not partner:
            raise HTTPException(status_code=404, detail="Lead or partner not found")

        fee = float(partner["fee_per_lead"] or Config.FEE_PER_LEAD)
        pi_id = None
        client_secret = None
        charge_status = "authorized"

        if has_stripe and stripe.api_key and stripe.api_key.startswith("sk_"):
            try:
                pi = stripe.PaymentIntent.create(
                    amount=int(fee * 100),
                    currency="usd",
                    payment_method_types=["card"],
                    capture_method="manual",
                    metadata={
                        "lead_id": b.lead_id,
                        "partner_id": b.partner_id,
                        "type": "lead_fee",
                    },
                )
                pi_id = pi.id
                client_secret = pi.client_secret
            except Exception as e:
                charge_status = "failed"
                logger.error(f"Stripe error: {e}")
        else:
            pi_id = "pi_simulated_" + str(uuid.uuid4())[:8]

        db.execute(
            """
            UPDATE leads SET matched_partner_id=?, status=?, stripe_charge_id=?, charge_status=?, fee_collected=?
            WHERE id=?
            """,
            (b.partner_id, "sent", pi_id, charge_status, fee, b.lead_id),
        )
        db.execute(
            """
            INSERT INTO payments (id, lead_id, partner_id, amount, currency, stripe_charge_id, type, status, created_at)
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (
                str(uuid.uuid4()), b.lead_id, b.partner_id, fee, "usd", pi_id,
                "lead_fee", "pending", dt.datetime.utcnow(),
            ),
        )
    logger.info(f"Book routing: lead={b.lead_id} partner={b.partner_id}")
    return {
        "success": True,
        "payment_intent_id": pi_id,
        "client_secret": client_secret,
        "status": "sent",
        "fee": fee,
    }


@app.post("/api/capture")
def capture(ci: CaptureIn):
    with get_db() as db:
        lead = db.execute("SELECT * FROM leads WHERE id=?", (ci.lead_id,)).fetchone()
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        partner = get_partner_by_api_key(db, ci.partner_api_key)
        if not partner:
            raise HTTPException(status_code=403, detail="Invalid partner credentials")

        if ci.action == "accept":
            if (
                has_stripe
                and stripe.api_key
                and lead["stripe_charge_id"]
                and not lead["stripe_charge_id"].startswith("pi_simulated")
            ):
                try:
                    stripe.PaymentIntent.capture(lead["stripe_charge_id"])
                except Exception as e:
                    logger.error(f"Stripe capture failed: {e}")

            db.execute(
                "UPDATE leads SET status=?, charge_status=? WHERE id=?",
                ("booked", "captured", ci.lead_id),
            )
            db.execute(
                "UPDATE payments SET status=? WHERE stripe_charge_id=?",
                ("completed", lead["stripe_charge_id"]),
            )
            db.execute(
                """
                UPDATE matches SET partner_accepted=1, partner_responded_at=?
                WHERE lead_id=? AND partner_id=?
                """,
                (dt.datetime.utcnow(), ci.lead_id, partner["id"]),
            )
            logger.info(f"Lead {ci.lead_id} accepted by partner {partner['id']}")
            return {
                "success": True,
                "lead_id": ci.lead_id,
                "status": "booked",
                "message": "Lead accepted. Fee captured.",
            }

        elif ci.action == "reject":
            if (
                has_stripe
                and stripe.api_key
                and lead["stripe_charge_id"]
                and not lead["stripe_charge_id"].startswith("pi_simulated")
            ):
                try:
                    stripe.PaymentIntent.cancel(lead["stripe_charge_id"])
                except Exception as e:
                    logger.error(f"Stripe cancel failed: {e}")

            db.execute(
                "UPDATE leads SET status=?, charge_status=?, matched_partner_id=NULL WHERE id=?",
                ("cancelled", "refunded", ci.lead_id),
            )
            db.execute(
                "UPDATE payments SET status=? WHERE stripe_charge_id=?",
                ("refunded", lead["stripe_charge_id"]),
            )
            db.execute(
                """
                UPDATE matches SET partner_accepted=0, partner_responded_at=?
                WHERE lead_id=? AND partner_id=?
                """,
                (dt.datetime.utcnow(), ci.lead_id, partner["id"]),
            )
            logger.info(f"Lead {ci.lead_id} rejected by partner {partner['id']}")
            return {
                "success": True,
                "lead_id": ci.lead_id,
                "status": "rejected",
                "message": "Lead rejected. Hold released.",
            }

        raise HTTPException(status_code=400, detail="Action must be accept or reject")

# ── Partner dashboard API ────────────────────────────────
@app.get("/api/partner/leads")
def partner_leads(
    x_api_key: Optional[str] = Header(default=None),
    partner_id: Optional[str] = None,
):
    with get_db() as db:
        partner = require_partner(db, x_api_key, partner_id)

        rows = db.execute(
            """
            SELECT m.*, l.name, l.phone, l.zip, l.service_type, l.bedrooms, l.bathrooms, l.status as lead_status
            FROM matches m JOIN leads l ON m.lead_id = l.id
            WHERE m.partner_id = ? ORDER BY m.created_at DESC LIMIT 50
            """,
            (partner["id"],),
        ).fetchall()
        out = [
            {
                "lead_id": r["lead_id"],
                "name": r["name"],
                "phone": r["phone"],
                "zip": r["zip"],
                "service_type": r["service_type"],
                "bedrooms": r["bedrooms"],
                "bathrooms": r["bathrooms"],
                "est_price": r["est_price"],
                "score": r["score"],
                "match_status": r["partner_accepted"],
                "lead_status": r["lead_status"],
                "created_at": r["created_at"],
                "updated_at": r["partner_responded_at"],
            }
            for r in rows
        ]
        return {
            "partner_name": partner["name"],
            "partner": {"id": partner["id"], "rating": partner["rating"]},
            "leads": out,
        }


@app.get("/api/partner/stats")
def partner_stats(x_api_key: str = Header(...)):
    with get_db() as db:
        partner = get_partner_by_api_key(db, x_api_key)
        if not partner:
            raise HTTPException(status_code=403, detail="Invalid API key")

        total_leads = db.execute(
            "SELECT count(*) FROM matches WHERE partner_id=?", (partner["id"],)
        ).fetchone()[0]
        today = dt.datetime.utcnow().strftime("%Y-%m-%d")
        today_leads = db.execute(
            "SELECT count(*) FROM matches WHERE partner_id=? AND date(created_at)=?",
            (partner["id"], today),
        ).fetchone()[0]
        accepted = db.execute(
            "SELECT count(*) FROM matches WHERE partner_id=? AND partner_accepted=1",
            (partner["id"],),
        ).fetchone()[0]
        revenue = db.execute(
            """
            SELECT COALESCE(SUM(amount), 0) FROM payments
            WHERE partner_id=? AND status='completed'
            """,
            (partner["id"],),
        ).fetchone()[0]
        return {
            "partner_name": partner["name"],
            "today_leads": today_leads,
            "total_leads": total_leads,
            "accepted": accepted,
            "revenue": round(revenue, 2),
        }


@app.post("/api/partner/reply")
def partner_reply(x_api_key: str = Header(...), reply: ReplyIn = None):
    with get_db() as db:
        partner = get_partner_by_api_key(db, x_api_key)
        if not partner:
            raise HTTPException(status_code=403, detail="Invalid API key")

        touch_id = str(uuid.uuid4())
        db.execute(
            """
            INSERT INTO touchpoints (id, lead_id, step, channel, content, scheduled_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                touch_id,
                reply.thread_id if reply else None,
                1,
                "partner_reply",
                reply.body if reply else "",
                dt.datetime.utcnow(),
                "sent",
            ),
        )
        return {
            "success": True,
            "touchpoint_id": touch_id,
            "partner": partner["name"],
        }

# ── Admin routes ─────────────────────────────────────────
@app.post("/api/admin/partner")
def create_partner(p: PartnerCreate):
    api_key = "pk_test_" + hashlib.sha256(os.urandom(32)).hexdigest()[:24]
    pid = str(uuid.uuid4())
    with get_db() as db:
        db.execute(
            """
            INSERT INTO partners (id, name, email, phone, city, state, zip, status, api_key, fee_per_lead)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            (pid, p.name, p.email, p.phone, p.city, p.state, p.zip, "active", api_key, p.fee_per_lead),
        )
    logger.info(f"Admin created partner: {pid}")
    return {"success": True, "api_key": api_key}


@app.get("/api/admin/stats")
def admin_stats():
    with get_db() as db:
        return {
            "leads": db.execute("SELECT count(*) FROM leads").fetchone()[0],
            "partners": db.execute("SELECT count(*) FROM partners").fetchone()[0],
            "revenue": round(
                db.execute(
                    "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE status='completed'"
                ).fetchone()[0],
                2,
            ),
            "today_leads": db.execute(
                "SELECT count(*) FROM leads WHERE date(created_at)=?",
                (dt.datetime.utcnow().strftime("%Y-%m-%d"),),
            ).fetchone()[0],
            "jobs": db.execute("SELECT count(*) FROM jobs").fetchone()[0],
            "completed_jobs": db.execute(
                "SELECT count(*) FROM jobs WHERE status='completed'"
            ).fetchone()[0],
            "pending_jobs": db.execute(
                "SELECT count(*) FROM jobs WHERE status='pending'"
            ).fetchone()[0],
            "margin": round(
                db.execute(
                    "SELECT COALESCE(SUM(customer_price - partner_cost), 0) FROM jobs WHERE status='completed'"
                ).fetchone()[0],
                2,
            ),
        }


@app.get("/api/admin/leads")
def admin_leads(limit: int = 50):
    if limit < 1 or limit > 1000:
        raise HTTPException(status_code=400, detail="limit must be 1-1000")
    with get_db() as db:
        rows = db.execute(
            """
            SELECT l.*, p.name as partner_name
            FROM leads l LEFT JOIN partners p ON l.matched_partner_id = p.id
            ORDER BY l.created_at DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [{k: r[k] for k in r.keys()} for r in rows]

# ── Mobile partner jobs ──────────────────────────────────
@app.get("/api/admin/export/jobs")
def admin_export_jobs_csv():
    from fastapi.responses import PlainTextResponse
    with get_db() as db:
        rows = db.execute("""SELECT id,created_at,customer_name,zip,service_type,bedrooms,bathrooms,
            status,customer_price,partner_cost,assigned_to_name,assigned_to_phone
            FROM jobs ORDER BY created_at DESC""").fetchall()
    lines = ["id,created_at,customer_name,zip,service_type,bedrooms,bathrooms,status,customer_price,partner_cost,margin,partner_name,partner_phone"]
    for r in rows:
        lines.append(
            f'"{r["id"]}",{r["created_at"]},{r["customer_name"] or ""},{r["zip"] or ""},'
            f'"{r["service_type"]}",{r["bedrooms"] or 0},{r["bathrooms"] or 0},'
            f'"{r["status"]}",{r["customer_price"] or 0},{r["partner_cost"] or 0},'
            f'{(r["customer_price"] or 0) - (r["partner_cost"] or 0)},'
            f'"{r["assigned_to_name"] or ""}","{r["assigned_to_phone"] or ""}"'
        )
    return PlainTextResponse(content="\n".join(lines), media_type="text/csv")


@app.get("/api/partner/jobs")
def partner_jobs(
    x_api_key: Optional[str] = Header(default=None),
    partner_id: Optional[str] = None,
):
    """
    Returns jobs for a partner. Requires API key auth by default,
    or partner_id for demo/testing scenarios.
    """
    with get_db() as db:
        partner = require_partner(db, x_api_key, partner_id)

        rows = db.execute(
            """
            SELECT j.* FROM jobs j
            WHERE (j.assigned_partner_id = ? AND j.status IN ('dispatched', 'pending', 'accepted', 'completed'))
            OR (j.status = 'pending' AND j.assigned_partner_id IS NULL)
            ORDER BY j.created_at DESC LIMIT 100
            """,
            (partner["id"],),
        ).fetchall()

        out = [{k: r[k] for k in r.keys()} for r in rows]
        return {
            "success": True,
            "partner": {
                "id": partner["id"],
                "name": partner["name"],
                "rating": partner["rating"],
            },
            "jobs": out,
        }

# ── Static files ─────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read_html(path: str) -> str:
    if not os.path.exists(path):
        logger.error(f"Static file not found: {path}")
        raise HTTPException(status_code=404, detail="Page not found")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


@app.get("/", response_class=HTMLResponse)
def serve_landing():
    path = os.path.join(BASE_DIR, "landing", "index.html")
    html = read_html(path)
    html = html.replace("http://localhost:8000", "")
    return HTMLResponse(content=html)


@app.get("/partner", response_class=HTMLResponse)
def serve_partner_page():
    path = os.path.join(BASE_DIR, "landing", "partner.html")
    return HTMLResponse(content=read_html(path))


@app.get("/mobiledash", response_class=HTMLResponse)
def serve_mobiledash():
    path = os.path.join(BASE_DIR, "dashboard", "mobiledash.html")
    return HTMLResponse(content=read_html(path))


@app.get("/dashboard", response_class=HTMLResponse)
def serve_dashboard():
    path = os.path.join(BASE_DIR, "dashboard", "index.html")
    return HTMLResponse(content=read_html(path))


@app.get("/outreach/{path:path}")
def serve_outreach(path: str):
    """
    Serve outreach files. Directory traversal is blocked by FastAPI's path parameter
    but we also validate the resolved path stays within the outreach directory.
    """
    base = os.path.join(BASE_DIR, "scripts", "outreach_pack")
    full = os.path.normpath(os.path.join(base, path))
    # Security: ensure resolved path is within the allowed directory
    if not full.startswith(os.path.normpath(base) + os.sep) and full != os.path.normpath(base):
        raise HTTPException(status_code=403, detail="Access denied")
    if not os.path.exists(full) or not os.path.isfile(full):
        raise HTTPException(status_code=404, detail="File not found")
    return HTMLResponse(content=read_html(full))


@app.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return "User-agent: *\nAllow: /\n"


@app.get("/favicon.ico")
def favicon():
    return JSONResponse({}, status_code=204)

# ── Entrypoint ───────────────────────────────────────────
if __name__ == "__main__":
    uvicorn.run(
        app,
        host=Config.HOST,
        port=Config.PORT,
        reload=Config.DEBUG,
        access_log=Config.DEBUG,
    )
