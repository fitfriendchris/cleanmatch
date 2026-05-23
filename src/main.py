from fastapi import FastAPI, HTTPException, Header
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from typing import Optional
import os, sqlite3, uuid, hashlib, datetime as dt
from contextlib import contextmanager

# -- Optional Stripe --
try:
    import stripe
    has_stripe = True
except ImportError:
    stripe = None
    has_stripe = False

# -- Config from env (Render compatible) --
DB_PATH = os.environ.get("DB_PATH", os.path.expanduser("~/Documents/Claude/Projects/maid-lead-marketplace/data/marketplace.db"))
STRIPE_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
if has_stripe and STRIPE_KEY.startswith("sk_"):
    stripe.api_key = STRIPE_KEY
FEE_PER_LEAD = float(os.environ.get("FEE_PER_LEAD", "25.00"))

app = FastAPI(title="CleanMatch Marketplace API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])

@contextmanager
def get_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()

# ─── Init DB ─────────────────────────────────────────────
def init_db():
    schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
    with get_db() as db:
        with open(schema_path) as f:
            db.executescript(f.read())
        cur = db.execute("SELECT count(*) FROM partners")
        if cur.fetchone()[0] == 0:
            demo_id = str(uuid.uuid4())
            api_key = "pk_test_" + hashlib.sha256(os.urandom(32)).hexdigest()[:24]
            db.execute('''
                INSERT INTO partners (id,name,email,phone,city,state,zip,status,api_key,
                  flat_rate_1bed,flat_rate_2bed,flat_rate_3bed,flat_rate_4bed,flat_rate_5bed,
                  deep_clean_multiplier,move_clean_multiplier,recurring_discount_percent,
                  rating,review_count,fee_per_lead,webhook_url)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ''', (
                demo_id, "Sparkle Maid Co", "demo@sparklemaid.test", "+1-555-0100",
                "Houston", "TX", "77001", "active", api_key,
                95.0, 125.0, 155.0, 185.0, 225.0,
                1.5, 2.0, 15,
                4.8, 120, 25.0, ""
            ))
        db.commit()

# ─── Models ──────────────────────────────────────────────
class QuoteIn(BaseModel):
    zip: str
    service_type: str
    bedrooms: int = 1
    bathrooms: int = 1
    name: str
    phone: str
    email: str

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

class ReplyIn(BaseModel):
    from_name: str
    from_email: str
    subject: str
    body: str
    thread_id: Optional[str] = None

# ─── Helpers ─────────────────────────────────────────────
def est_price(bedrooms, service_type, p):
    bed = min(max(bedrooms, 1), 5)
    base = float(p[f'flat_rate_{bed}bed'])
    m = {'deep': float(p['deep_clean_multiplier']), 'move': float(p['move_clean_multiplier'])}
    if service_type in m:
        base *= m[service_type]
    elif service_type == "recurring":
        base *= (1 - int(p['recurring_discount_percent']) / 100)
    return round(base, 2)

def score_partner(p, est):
    return round((float(p['rating']) * 20) + (int(p['review_count']) * 0.01) - max(0, est - 100) * 0.3, 2)

# ─── Routes ──────────────────────────────────────────────
@app.on_event("startup")
def startup():
    init_db()

@app.get("/api/health")
def health():
    return {"status": "ok", "version": "1.0", "stripe_active": has_stripe and bool(stripe.api_key)}

@app.post("/api/quote")
def create_quote(q: QuoteIn):
    with get_db() as db:
        lead_id = str(uuid.uuid4())
        db.execute('''
            INSERT INTO leads (id,zip,service_type,bedrooms,bathrooms,name,phone,email,status,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        ''', (lead_id, q.zip, q.service_type, q.bedrooms, q.bathrooms, q.name, q.phone, q.email, "new", dt.datetime.utcnow()))

        rows = db.execute("SELECT * FROM partners WHERE status='active' AND zip=? ORDER BY rating DESC", (q.zip,)).fetchall()
        if not rows:
            rows = db.execute("SELECT * FROM partners WHERE status='active' ORDER BY rating DESC LIMIT 5").fetchall()

        scored = [{"partner_id": p['id'], "name": p['name'], "rating": p['rating'],
                   "reviews": p['review_count'], "est_price": est_price(q.bedrooms, q.service_type, p),
                   "score": score_partner(p, est_price(q.bedrooms, q.service_type, p)),
                   "city": p['city'], "state": p['state'], "zip": p['zip']} for p in rows]
        scored.sort(key=lambda x: x['score'], reverse=True)
        top3 = scored[:3]

        for m in top3:
            db.execute('''INSERT INTO matches (lead_id,partner_id,est_price,score) VALUES (?,?,?,?)''',
                       (lead_id, m['partner_id'], m['est_price'], m['score']))

        db.execute("UPDATE leads SET status=? WHERE id=?", ("matched" if top3 else "no-coverage", lead_id))
        return {"lead_id": lead_id, "matches": top3, "count": len(top3)}

@app.post("/api/book")
def book_routing(b: BookIn):
    with get_db() as db:
        lead = db.execute("SELECT * FROM leads WHERE id=?", (b.lead_id,)).fetchone()
        partner = db.execute("SELECT * FROM partners WHERE id=?", (b.partner_id,)).fetchone()
        if not lead or not partner:
            raise HTTPException(status_code=404, detail="Lead or partner not found")

        fee = float(partner['fee_per_lead'] or FEE_PER_LEAD)
        pi_id = None
        client_secret = None
        charge_status = "authorized"

        if has_stripe and stripe.api_key and stripe.api_key.startswith("sk_"):
            try:
                pi = stripe.PaymentIntent.create(
                    amount=int(fee * 100), currency="usd",
                    payment_method_types=["card"], capture_method="manual",
                    metadata={"lead_id": b.lead_id, "partner_id": b.partner_id, "type": "lead_fee"}
                )
                pi_id = pi.id
                client_secret = pi.client_secret
            except Exception as e:
                charge_status = "failed"
                print(f"[stripe] error: {e}")
        else:
            pi_id = "pi_simulated_" + str(uuid.uuid4())[:8]

        db.execute('''
            UPDATE leads SET matched_partner_id=?,status=?,stripe_charge_id=?,charge_status=?,fee_collected=? WHERE id=?
        ''', (b.partner_id, "sent", pi_id, charge_status, fee, b.lead_id))

        db.execute('''
            INSERT INTO payments (id,lead_id,partner_id,amount,currency,stripe_charge_id,type,status,created_at)
            VALUES (?,?,?,?,?,?,?,?,?)
        ''', (str(uuid.uuid4()), b.lead_id, b.partner_id, fee, "usd", pi_id, "lead_fee", "pending", dt.datetime.utcnow()))

        return {"success": True, "payment_intent_id": pi_id, "client_secret": client_secret,
                "status": "sent", "fee": fee}

@app.post("/api/capture")
def capture(ci: CaptureIn):
    with get_db() as db:
        lead = db.execute("SELECT * FROM leads WHERE id=?", (ci.lead_id,)).fetchone()
        if not lead:
            raise HTTPException(status_code=404, detail="Lead not found")

        partner = db.execute("SELECT * FROM partners WHERE id=?", (lead['matched_partner_id'],)).fetchone()
        if not partner or partner['api_key'] != ci.partner_api_key:
            raise HTTPException(status_code=403, detail="Invalid partner credentials")

        if ci.action == "accept":
            if has_stripe and stripe.api_key and lead['stripe_charge_id'] and not lead['stripe_charge_id'].startswith("pi_simulated"):
                try:
                    stripe.PaymentIntent.capture(lead['stripe_charge_id'])
                except Exception as e:
                    print(f"[stripe] capture failed: {e}")
            db.execute("UPDATE leads SET status=?,charge_status=? WHERE id=?", ("booked", "captured", ci.lead_id))
            db.execute("UPDATE payments SET status=? WHERE stripe_charge_id=?", ("completed", lead['stripe_charge_id']))
            db.execute("UPDATE matches SET partner_accepted=1,partner_responded_at=? WHERE lead_id=? AND partner_id=?",
                       (dt.datetime.utcnow(), ci.lead_id, partner['id']))
            return {"success": True, "lead_id": ci.lead_id, "status": "booked", "message": "Lead accepted. Fee captured."}

        elif ci.action == "reject":
            if has_stripe and stripe.api_key and lead['stripe_charge_id'] and not lead['stripe_charge_id'].startswith("pi_simulated"):
                try:
                    stripe.PaymentIntent.cancel(lead['stripe_charge_id'])
                except Exception as e:
                    print(f"[stripe] cancel failed: {e}")
            db.execute("UPDATE leads SET status=?,charge_status=?,matched_partner_id=NULL WHERE id=?",
                       ("cancelled", "refunded", ci.lead_id))
            db.execute("UPDATE payments SET status=? WHERE stripe_charge_id=?", ("refunded", lead['stripe_charge_id']))
            db.execute("UPDATE matches SET partner_accepted=0,partner_responded_at=? WHERE lead_id=? AND partner_id=?",
                       (dt.datetime.utcnow(), ci.lead_id, partner['id']))
            return {"success": True, "lead_id": ci.lead_id, "status": "rejected", "message": "Lead rejected. Hold released."}

        raise HTTPException(status_code=400, detail="Action must be accept or reject")

# ─── Partner Dashboard API ───────────────────────────────

@app.get("/api/partner/leads")
def partner_leads(x_api_key: str = Header(...)):
    with get_db() as db:
        partner = db.execute("SELECT * FROM partners WHERE api_key=?", (x_api_key,)).fetchone()
        if not partner:
            raise HTTPException(status_code=403, detail="Invalid API key")
        rows = db.execute('''
            SELECT m.*, l.name, l.phone, l.zip, l.service_type, l.bedrooms, l.bathrooms, l.status as lead_status
            FROM matches m JOIN leads l ON m.lead_id = l.id
            WHERE m.partner_id = ? ORDER BY m.created_at DESC LIMIT 50
        ''', (partner['id'],)).fetchall()
        out = [
            {"lead_id": r['lead_id'], "name": r['name'], "phone": r['phone'], "zip": r['zip'],
             "service_type": r['service_type'], "bedrooms": r['bedrooms'], "bathrooms": r['bathrooms'],
             "est_price": r['est_price'], "score": r['score'],
             "match_status": r['partner_accepted'], "lead_status": r['lead_status'], "created_at": r['created_at']}
            for r in rows
        ]
        return {"partner_name": partner['name'], "leads": out}

@app.get("/api/partner/stats")
def partner_stats(x_api_key: str = Header(...)):
    with get_db() as db:
        partner = db.execute("SELECT * FROM partners WHERE api_key=?", (x_api_key,)).fetchone()
        if not partner:
            raise HTTPException(status_code=403, detail="Invalid API key")
        total_leads = db.execute("SELECT count(*) FROM matches WHERE partner_id=?", (partner['id'],)).fetchone()[0]
        today = dt.datetime.utcnow().strftime("%Y-%m-%d")
        today_leads = db.execute("SELECT count(*) FROM matches WHERE partner_id=? AND date(created_at)=?",
                                 (partner['id'], today)).fetchone()[0]
        accepted = db.execute("SELECT count(*) FROM matches WHERE partner_id=? AND partner_accepted=1",
                               (partner['id'],)).fetchone()[0]
        revenue = db.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE partner_id=? AND status='completed'",
                               (partner['id'],)).fetchone()[0]
        return {"partner_name": partner['name'], "today_leads": today_leads, "total_leads": total_leads,
                "accepted": accepted, "revenue": round(revenue, 2)}

@app.post("/api/partner/reply")
def partner_reply(x_api_key: str = Header(...), reply: ReplyIn = None):
    """Allow partner to reply to a lead thread."""
    with get_db() as db:
        partner = db.execute("SELECT * FROM partners WHERE api_key=?", (x_api_key,)).fetchone()
        if not partner:
            raise HTTPException(status_code=403, detail="Invalid API key")
        # Store touchpoint
        touch_id = str(uuid.uuid4())
        db.execute('''
            INSERT INTO touchpoints (id, lead_id, step, channel, content, scheduled_at, status)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            touch_id,
            reply.thread_id if reply else None,
            1,
            "partner_reply",
            reply.body if reply else "",
            dt.datetime.utcnow(),
            "sent"
        ))
        return {"success": True, "touchpoint_id": touch_id, "partner": partner['name']}

# ─── Admin Routes ────────────────────────────────────────
@app.post("/api/admin/partner")
def create_partner(p: PartnerCreate):
    api_key = "pk_test_" + hashlib.sha256(os.urandom(32)).hexdigest()[:24]
    pid = str(uuid.uuid4())
    with get_db() as db:
        db.execute('''
            INSERT INTO partners (id,name,email,phone,city,state,zip,status,api_key,fee_per_lead)
            VALUES (?,?,?,?,?,?,?,?,?,?)
        ''', (pid, p.name, p.email, p.phone, p.city, p.state, p.zip, "active", api_key, p.fee_per_lead))
        return {"success": True, "api_key": api_key}

@app.get("/api/admin/stats")
def admin_stats():
    with get_db() as db:
        return {
            "leads": db.execute("SELECT count(*) FROM leads").fetchone()[0],
            "partners": db.execute("SELECT count(*) FROM partners").fetchone()[0],
            "revenue": round(db.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE status='completed'").fetchone()[0], 2),
            "today_leads": db.execute("SELECT count(*) FROM leads WHERE date(created_at)=?",
                                       (dt.datetime.utcnow().strftime("%Y-%m-%d"),)).fetchone()[0]
        }

@app.get("/api/admin/leads")
def admin_leads(limit: int = 50):
    with get_db() as db:
        rows = db.execute('''
            SELECT l.*, p.name as partner_name FROM leads l LEFT JOIN partners p ON l.matched_partner_id = p.id
            ORDER BY l.created_at DESC LIMIT ?
        ''', (limit,)).fetchall()
        return [{k: r[k] for k in r.keys()} for r in rows]

# ─── Static Files ────────────────────────────────────────
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PROJECT_DIR = os.path.expanduser("~/Documents/Claude/Projects/maid-lead-marketplace")

@app.get("/", response_class=HTMLResponse)
def serve_landing():
    path = os.path.join(BASE_DIR, "landing", "index.html")
    with open(path) as f:
        html = f.read()
    html = html.replace("http://localhost:8000", "")
    return HTMLResponse(content=html)

@app.get("/dashboard", response_class=HTMLResponse)
def serve_dashboard():
    path = os.path.join(BASE_DIR, "dashboard", "index.html")
    with open(path) as f:
        html = f.read()
    return HTMLResponse(content=html)

@app.get("/outreach/{path:path}")
def serve_outreach(path: str):
    """Serve generated outreach files for easy access."""
    full = os.path.join(BASE_DIR, "scripts", "outreach_pack", path)
    if os.path.exists(full):
        return HTMLResponse(content=open(full).read())
    raise HTTPException(status_code=404)

# ─── Entrypoint ──────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
