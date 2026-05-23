#!/usr/bin/env python3
"""
partner_outreach_hyper_personalized.py

Reads an enriched partner CSV and writes emails that look handcrafted —
referencing the company's actual address, services, review count, neighborhood,
and a personalized hook so it never reads like a template.

CSV columns (required):
  name, company, address, city, zip, email, phone, website
Optional / used for personalization:
  services, reviews, notes

Usage:
  python3 partner_outreach_hyper_personalized.py partner_leads_personalized.csv \
    --fee-pct 15 --my-name "Chris Benavides" --my-phone "(713) 555-0199" \
    --output ./hyper_emails
"""
import argparse
import csv
import os
import random
import re
import sys
from pathlib import Path

random.seed(42)

def slugify(s):
    return re.sub(r"[^\w]+", "_", s).strip("_").lower()

def neighborhood_from_address(addr):
    """Naive neighborhood guess from street names common in Houston."""
    addr = addr.lower()
    if any(w in addr for w in ["westheimer", "montrose", "river oaks", "upper kirby"]):
        return "the Montrose / River Oaks corridor"
    if any(w in addr for w in ["navigation", "east end", "lawndale", "gulfgate"]):
        return "East Houston"
    if any(w in addr for w in ["richmond", "midtown", "museum district", "braeswood"]):
        return "Midtown / Museum District"
    if any(w in addr for w in ["bellaire", "galleria", "tanglewood", "post oak"]):
        return "the Galleria / Tanglewood area"
    if any(w in addr for w in ["memorial", "energy corridor", "katy fwy"]):
        return "Energy Corridor / Memorial"
    return addr.split(",")[0].rsplit(" ", 1)[0].title() + " area"

def service_hook(services):
    svcs = [s.strip() for s in (services or "").split("+") if s.strip()]
    if not svcs:
        return "cleaning services"
    if len(svcs) >= 3:
        return f"{svcs[0].lower()}, {svcs[1].lower()}, and {svcs[2].lower()}"
    return ", ".join(s.lower() for s in svcs)

def build_email(row, config):
    name = row.get("name", "").strip()
    company = row.get("company", "").strip()
    address = row.get("address", "").strip()
    city = row.get("city", "").strip()
    zipc = row.get("zip", "").strip()
    email = row.get("email", "").strip()
    services = row.get("services", "").strip()
    reviews = row.get("reviews", "").strip()
    notes = row.get("notes", "").strip()
    neighborhood = neighborhood_from_address(address)
    svc_text = service_hook(services)

    # Pick one of several personalized hooks so emails don't all look the same
    templates = []

    # Hook 1: Address-driven — "I was driving past..."
    templates.append(f"""Subject: {company} — quick question about growth

Hi {name},

I was looking up cleaning services around {neighborhood} and came across {company} at {address}.

I run a small local lead-gen service that sends verified job requests to cleaning pros in {city}. Homeowners submit their details — square footage, service type, address — and we route the request in real time to one partner in that zip.

Since you already handle {svc_text} out of that location, I wanted to reach out first before I reach out to other companies nearby.

The model is simple: you pay only when you accept and confirm a booking. I keep a {config['fee_pct']}% commission. No monthly fee, no setup cost.

A few questions if you have 30 seconds:
- Are you currently looking to fill gaps in your schedule?
- Do you have a flat-rate or hourly pricing structure?
- What radius do you usually cover from {address.split(',')[0]}?

If this sounds like something worth testing, reply here and I can send the partner agreement + your private dashboard login.

Best,
{config['my_name']}
{config['my_phone']}
""")

    # Hook 2: Service-mix angle — "I saw you do X and Y..."
    templates.append(f"""Subject: {company} — filling scheduling gaps?

Hi {name},

I came across {company} while researching {city} cleaning companies. I noticed you specialize in {svc_text} — that's a strong mix. A lot of the leads coming through our platform lately are exactly that: move-in/out turnovers + recurring residential.

We run a pay-per-confirmed-booking lead service. No monthly fees. No exclusivity lock. You get a private dashboard with live leads. Accept what you want, reject what you don't.

We keep {config['fee_pct']}% of the confirmed job total. You get the rest + the customer for repeat business. That's the whole deal.

I'd love to send you a lead this week as a test run. What's the best way to reach you quickly — text or email?

{config['my_name']}
{config['my_phone']}
""")

    # Hook 3: Review / reputation angle
    if reviews and reviews.isdigit() and int(reviews) > 10:
        templates.append(f"""Subject: {company} — {reviews} reviews and still growing

Hi {name},

I saw {company}'s {reviews} reviews online. That's real social proof — you're clearly doing something right out of {neighborhood}.

I run a lead-referral service for {city} home cleaners. The way it works: we drive ads, SEO, and partner referrals to collect homeowners actively looking for a cleaner. When a quote request comes in, we send it instantly to one partner in that zip.

You accept or reject in real time. If you accept and confirm the job, we bill a {config['fee_pct']}% fee. If you decline, it's free.

The reason I'm reaching out directly: I want to make sure {company} sees the leads before I open this zip code to other companies.

Do you have a few minutes this week for a quick call?

{config['my_name']}
{config['my_phone']}
""")

    # Hook 4: Notes-driven (if notes provided)
    if notes:
        templates.append(f"""Subject: {company} — matching leads to {notes.split(',')[0].strip()}

Hi {name},

I found {company} while mapping cleaning services in {city}. I saw that you're {notes.lower()}.

That lines up perfectly with what we're seeing from homeowners on our platform — most requests are {svc_text if len(svc_text) < 60 else 'residential cleans in the same area'}.

I run a local lead-matching service: customer requests a quote, we send it to one partner in that zip. Partner accepts or rejects. If accepted and confirmed, we keep {config['fee_pct']}%. No booking, no charge.

Would you want to get the first few leads as a test? No agreement needed to start — just a quick email back.

{config['my_name']}
{config['my_phone']}
""")

    # Hook 5: Zip-specific scarcity
    templates.append(f"""Subject: {company} — who gets the {zipc} leads?

Hi {name},

I'm onboarding partner cleaners zip by zip in {city} to avoid oversaturating any area.

Right now I'm looking for one primary partner for the {zipc} zone — {neighborhood} — and {company} at {address.split(',')[0]} is the first company I reached out to.

The service is straightforward: verified homeowner submits cleaning request → we send it to your dashboard instantly → you accept or reject → if accepted and confirmed, we bill {config['fee_pct']}%.

No monthly. No setup. No exclusivity.

Wanted to check if you're open to new client acquisition before I reach out to anyone else in {zipc}.

Reply "yes" and I'll send the partner agreement and dashboard credentials.

{config['my_name']}
{config['my_phone']}
""")

    return random.choice(templates)

def generate(csv_path, output_dir, config):
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    written = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            company = row.get("company", "").strip()
            if not company:
                continue
            body = build_email(row, config)
            safe = slugify(company)
            fname = out / f"{safe}_personalized.txt"
            with open(fname, "w", encoding="utf-8") as of:
                of.write(body)
            written.append((company, str(fname)))

    print(f"Generated {len(written)} hyper-personalized emails in {out.resolve()}\n")
    for company, path in written:
        print(f"  {company} → {path}")

def main():
    parser = argparse.ArgumentParser(description="Hyper-personalized partner outreach generator")
    parser.add_argument("csv", help="Path to enriched partner leads CSV")
    parser.add_argument("--output", default="./hyper_emails")
    parser.add_argument("--fee-pct", default="15")
    parser.add_argument("--my-name", default="[Your Name]")
    parser.add_argument("--my-phone", default="[Your Phone]")
    args = parser.parse_args()

    config = {
        "fee_pct": args.fee_pct,
        "my_name": args.my_name,
        "my_phone": args.my_phone,
    }
    generate(args.csv, args.output, config)

if __name__ == "__main__":
    main()
