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
