PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS partners (
    id TEXT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    phone TEXT,
    city TEXT,
    state TEXT,
    zip TEXT,
    status TEXT DEFAULT 'active',
    api_key TEXT UNIQUE,
    flat_rate_1bed REAL DEFAULT 95.0,
    flat_rate_2bed REAL DEFAULT 125.0,
    flat_rate_3bed REAL DEFAULT 155.0,
    flat_rate_4bed REAL DEFAULT 185.0,
    flat_rate_5bed REAL DEFAULT 225.0,
    deep_clean_multiplier REAL DEFAULT 1.5,
    move_clean_multiplier REAL DEFAULT 2.0,
    recurring_discount_percent INTEGER DEFAULT 15,
    rating REAL DEFAULT 5.0,
    review_count INTEGER DEFAULT 0,
    fee_per_lead REAL DEFAULT 25.0,
    webhook_url TEXT
);

CREATE INDEX IF NOT EXISTS idx_partners_zip ON partners(zip);
CREATE INDEX IF NOT EXISTS idx_partners_status ON partners(status);

CREATE TABLE IF NOT EXISTS leads (
    id TEXT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    name TEXT NOT NULL,
    email TEXT NOT NULL,
    phone TEXT,
    zip TEXT NOT NULL,
    city TEXT,
    state TEXT,
    service_type TEXT NOT NULL,
    bedrooms INTEGER,
    bathrooms INTEGER,
    status TEXT DEFAULT 'new',
    matched_partner_id TEXT REFERENCES partners(id),
    stripe_charge_id TEXT,
    charge_status TEXT DEFAULT 'pending',
    fee_collected REAL DEFAULT 0.0,
    utm_source TEXT,
    utm_medium TEXT,
    utm_campaign TEXT
);

CREATE INDEX IF NOT EXISTS idx_leads_status ON leads(status);
CREATE INDEX IF NOT EXISTS idx_leads_created ON leads(created_at);

CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    lead_id TEXT REFERENCES leads(id) ON DELETE CASCADE,
    partner_id TEXT REFERENCES partners(id) ON DELETE CASCADE,
    score REAL,
    est_price REAL,
    partner_accepted INTEGER DEFAULT NULL,
    partner_responded_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(lead_id, partner_id)
);

CREATE TABLE IF NOT EXISTS payments (
    id TEXT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    lead_id TEXT REFERENCES leads(id) ON DELETE CASCADE,
    partner_id TEXT REFERENCES partners(id) ON DELETE SET NULL,
    amount REAL NOT NULL,
    currency TEXT DEFAULT 'usd',
    stripe_charge_id TEXT,
    type TEXT DEFAULT 'lead_fee',
    status TEXT DEFAULT 'pending'
);

CREATE TABLE IF NOT EXISTS touchpoints (
    id TEXT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    lead_id TEXT REFERENCES leads(id) ON DELETE CASCADE,
    step INTEGER NOT NULL,
    channel TEXT NOT NULL,
    content TEXT,
    scheduled_at TIMESTAMP NOT NULL,
    sent_at TIMESTAMP,
    status TEXT DEFAULT 'scheduled'
);

-- ===========================================
-- CUSTOMER DIRECT BOOKING SCHEMA v2
-- ===========================================

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    customer_name TEXT NOT NULL,
    customer_phone TEXT NOT NULL,
    customer_email TEXT NOT NULL,
    address TEXT,
    zip TEXT NOT NULL,
    city TEXT,
    service_type TEXT NOT NULL,       -- recurring, deep, once, move
    bedrooms INTEGER,
    bathrooms INTEGER,
    notes TEXT,
    pref_date TIMESTAMP,
    status TEXT DEFAULT 'pending',    -- pending, matched, dispatched, accepted, completed, cancelled, no-show
    customer_price REAL NOT NULL,     -- what customer pays us
    partner_cost REAL,                -- what we pay partner (margin = price - cost)
    assigned_partner_id TEXT REFERENCES partners(id),
    dispatched_at TIMESTAMP,
    accepted_at TIMESTAMP,
    completed_at TIMESTAMP,
    cancelled_at TIMESTAMP,
    cancel_reason TEXT,
    assigned_to_name TEXT,            -- partner name at dispatch
    assigned_to_phone TEXT,           -- partner phone at dispatch
    utm_source TEXT,
    utm_medium TEXT,
    utm_campaign TEXT,
    fb_click_id TEXT,
    fb_pixel_id TEXT
);

CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_zip ON jobs(zip);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at);
CREATE INDEX IF NOT EXISTS idx_jobs_partner ON jobs(assigned_partner_id);

CREATE TABLE IF NOT EXISTS partner_applications (
    id TEXT PRIMARY KEY,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    first_name TEXT NOT NULL,
    last_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL,
    city TEXT,
    zip TEXT,
    experience_years TEXT,
    team_size TEXT,
    availability TEXT,
    note TEXT,
    status TEXT DEFAULT 'new',        -- new, approved, rejected, onboarding, active
    source TEXT DEFAULT 'website'
);

CREATE INDEX IF NOT EXISTS idx_pa_status ON partner_applications(status);

CREATE TABLE IF NOT EXISTS dispatch_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    job_id TEXT REFERENCES jobs(id) ON DELETE CASCADE,
    partner_id TEXT REFERENCES partners(id),
    channel TEXT DEFAULT 'sms',       -- sms, email, app_push
    status TEXT,                      -- sent, delivered, read, accepted, rejected, timeout
    response TEXT,
    response_at TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_dispatch_job ON dispatch_log(job_id);

CREATE TABLE IF NOT EXISTS margin_summary (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT UNIQUE,
    total_jobs INTEGER DEFAULT 0,
    total_revenue REAL DEFAULT 0,
    total_partner_cost REAL DEFAULT 0,
    total_margin REAL DEFAULT 0,
    avg_margin_percent REAL DEFAULT 0,
    cancelled_jobs INTEGER DEFAULT 0,
    cancelled_loss REAL DEFAULT 0
);
