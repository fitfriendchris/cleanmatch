-- Enable RLS
alter table if exists public.partners enable row level security;
alter table if exists public.leads enable row level security;
alter table if exists public.matches enable row level security;
alter table if exists public.payments enable row level security;

-- Partners table (maid services we negotiate with)
create table if not exists public.partners (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz default now(),
  name text not null,
  email text not null unique,
  phone text,
  address text,
  city text not null,
  state text not null,
  zip text not null,
  coverage_radius_miles int default 25,
  hourly_rate_low numeric(8,2) default 35.00,
  hourly_rate_high numeric(8,2) default 55.00,
  flat_rate_1bed numeric(8,2) default 95.00,
  flat_rate_2bed numeric(8,2) default 125.00,
  flat_rate_3bed numeric(8,2) default 155.00,
  flat_rate_4bed numeric(8,2) default 185.00,
  flat_rate_5bed numeric(8,2) default 225.00,
  deep_clean_multiplier numeric(3,2) default 1.50,
  move_clean_multiplier numeric(3,2) default 2.00,
  recurring_discount_percent int default 15,
  rating numeric(2,1) default 5.0,
  review_count int default 0,
  status text default 'pending',       -- pending, active, suspended
  stripe_account_id text,            -- for Connect payouts
  fee_per_lead numeric(8,2) default 25.00,
  fee_percent numeric(4,2) default 0.00,
  webhook_url text,
  api_key text unique,
  meta jsonb default '{}'
);

create index if not exists idx_partners_zip on public.partners(zip);
create index if not exists idx_partners_city on public.partners(city);
create index if not exists idx_partners_status on public.partners(status);

-- Leads table (customer submissions)
create table if not exists public.leads (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz default now(),
  name text not null,
  email text not null,
  phone text,
  zip text not null,
  city text,
  state text,
  service_type text not null,          -- recurring, deep, move
  bedrooms int,
  bathrooms int,
  square_feet int,
  preferred_date date,
  preferred_time text,
  special_notes text,
  utm_source text,
  utm_medium text,
  utm_campaign text,
  ip_hash text,
  status text default 'new',         -- new, matched, sent, booked, cancelled, no-coverage
  matched_partner_id uuid references public.partners(id),
  match_price numeric(8,2),
  stripe_charge_id text,
  charge_status text,                  -- pending, captured, refunded, failed
  fee_collected numeric(8,2) default 0.00,
  customer_feedback jsonb,
  meta jsonb default '{}'
);

create index if not exists idx_leads_status on public.leads(status);
create index if not exists idx_leads_zip on public.leads(zip);
create index if not exists idx_leads_created on public.leads(created_at);

-- Matches table (multi-match scoring)
create table if not exists public.matches (
  id uuid primary key default gen_random_uuid(),
  lead_id uuid references public.leads(id) on delete cascade,
  partner_id uuid references public.partners(id) on delete cascade,
  score numeric(5,2) default 0.00,    -- composite score
  est_price numeric(8,2),
  partner_accepted boolean default null,
  partner_responded_at timestamptz,
  created_at timestamptz default now(),
  unique(lead_id, partner_id)
);

-- Payments table (fee tracking)
create table if not exists public.payments (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz default now(),
  lead_id uuid references public.leads(id) on delete cascade,
  partner_id uuid references public.partners(id) on delete set null,
  amount numeric(8,2) not null,
  currency text default 'usd',
  stripe_charge_id text,
  stripe_transfer_id text,
  type text not null,                 -- lead_fee, booking_fee, recurring_fee
  status text default 'pending',     -- pending, completed, refunded, failed
  meta jsonb default '{}'
);

-- CRM touchpoints (automated sequences)
create table if not exists public.touchpoints (
  id uuid primary key default gen_random_uuid(),
  created_at timestamptz default now(),
  lead_id uuid references public.leads(id) on delete cascade,
  step int not null,                  -- sequence step
  channel text not null,              -- email, sms
  content text,
  scheduled_at timestamptz not null,
  sent_at timestamptz,
  opened_at timestamptz,
  clicked_at timestamptz,
  status text default 'scheduled'    -- scheduled, sent, delivered, failed
);

-- 5-minute partner acceptance window
create or replace function auto_decline_matches()
returns trigger as $$
begin
  update public.matches
  set partner_accepted = false
  where partner_accepted is null
    and created_at < now() - interval '5 minutes';
  return null;
end;
$$ language plpgsql;

-- Run every 2 minutes via pg_cron or edge schedule
create or replace function match_best_partner(lead_row public.leads)
returns uuid as $$
declare
  best_partner_id uuid;
begin
  select p.id into best_partner_id
  from public.partners p
  where p.status = 'active'
    and p.zip = lead_row.zip
  order by (
    (p.rating * 20)
    - (p.flat_rate_1bed - 80) * 0.5
    + p.review_count * 0.01
  ) desc
  limit 1;

  if best_partner_id is not null then
    insert into public.matches (lead_id, partner_id, est_price)
    select lead_row.id, p.id,
      case lead_row.service_type
        when 'deep' then p.flat_rate_1bed * p.deep_clean_multiplier
        when 'move' then p.flat_rate_1bed * p.move_clean_multiplier
        else p.flat_rate_1bed * (1 - p.recurring_discount_percent/100.0)
      end
    from public.partners p
    where p.id = best_partner_id;

    update public.leads set matched_partner_id = best_partner_id where id = lead_row.id;
  end if;

  return best_partner_id;
end;
$$ language plpgsql;

-- RLS policies: partners see only their own data
create policy "Partners see own rows" on public.partners
  for all using (auth.uid()::text = id::text or auth.role() = 'service_role');

create policy "Public read partners" on public.partners
  for select using (status = 'active');

create policy "Service role all leads" on public.leads
  for all using (auth.role() = 'service_role');

create policy "Service role all matches" on public.matches
  for all using (auth.role() = 'service_role');

-- Grant usage
grant usage on schema public to anon, authenticated, service_role;
grant all on public.partners to service_role;
grant all on public.leads to service_role;
grant all on public.matches to service_role;
grant all on public.payments to service_role;
grant all on public.touchpoints to service_role;
grant select on public.partners to anon;