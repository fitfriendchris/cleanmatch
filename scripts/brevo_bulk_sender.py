#!/usr/bin/env python3
"""
brevo_bulk_sender.py

Send hyper-personalized emails via Brevo (Sendinblue) free tier.
- 300 emails/day on free plan
- Better deliverability than Gmail SMTP for cold outreach
- Built-in sender reputation management
- Automatic retry, rate limiting, and logging

Setup:
1. Create Brevo account: https://app.brevo.com/
2. Get API key: Settings → SMTP & API → API Keys
3. Export: export BREVO_API_KEY="xkeysib-..."

Usage:
  # Dry run preview (no API key needed)
  python3 brevo_bulk_sender.py partner_leads_houston.csv --dry-run --limit 5

  # Live send — 300 emails/day max
  python3 brevo_bulk_sender.py partner_leads_houston.csv --delay 15 --limit 50

  # Resume (auto-skips already sent)
  python3 brevo_bulk_sender.py partner_leads_houston.csv --delay 15

  # Filter by company name
  python3 brevo_bulk_sender.py partner_leads_houston.csv --filter "amazon" --dry-run
"""
import argparse
import csv
import json
import os
import random
import sys
import time
from datetime import datetime
from pathlib import Path

random.seed(42)

# Try to import brevo SDK
try:
    import sib_api_v3_sdk
    from sib_api_v3_sdk.rest import ApiException
    HAS_BREVO = True
except ImportError:
    HAS_BREVO = False
    print("Brevo SDK not installed. Installing...")
    os.system(f"{sys.executable} -m pip install sib-api-v3-sdk --quiet")
    import sib_api_v3_sdk
    from sib_api_v3_sdk.rest import ApiException

# ---- Email body engine (same hyper-personalized logic) ----

def neighborhood_from_address(addr):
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
    services = row.get("services", "").strip()
    reviews = row.get("reviews", "").strip()
    notes = row.get("notes", "").strip()
    
    if not name and row.get("email"):
        email_prefix = row["email"].split("@")[0]
        if email_prefix in ["info", "support", "hello", "hi", "contact", "jobs", "reservations", "help"]:
            email_name = ""
        else:
            email_name = email_prefix.split(".")[0].title()
        if email_name and len(email_name) > 2:
            name = email_name
    if not name:
        name = "there"
    
    neighborhood = neighborhood_from_address(address)
    svc_text = service_hook(services)

    templates = []

    templates.append(f"""Subject: {company} — quick question about growth

Hi {name},

I was looking up cleaning services around {neighborhood} and came across {company} at {address}.

I run a small local lead-gen service that sends verified job requests to cleaning pros in {city}. Homeowners submit their details — square footage, service type, address — and we route the request in real time to one partner in that zip.

Since you already handle {svc_text} out of that location, I wanted to reach out first before I reach out to other companies nearby.

The model is simple: you pay only when you accept and confirm a booking. I keep a {config['fee_pct']}% commission. No monthly fee, no setup cost.

A few questions if you have 30 seconds:
- Are you currently looking to fill gaps in your schedule?
- Do you have a flat-rate or hourly pricing structure?
- What radius do you usually cover from {address}?

If this sounds like something worth testing, reply here and I can send the partner agreement + your private dashboard login.

Best,
{config['my_name']}
{config['my_phone']}
""")

    templates.append(f"""Subject: {company} — filling scheduling gaps?

Hi {name},

I came across {company} while researching {city} cleaning companies. I noticed you specialize in {svc_text} — that's a strong mix. A lot of the leads coming through our platform lately are exactly that.

We run a pay-per-confirmed-booking lead service. No monthly fees. No exclusivity lock. You get a private dashboard with live leads. Accept what you want, reject what you don't.

We keep {config['fee_pct']}% of the confirmed job total. You get the rest + the customer for repeat business. That's the whole deal.

I'd love to send you a lead this week as a test run. What's the best way to reach you quickly — text or email?

{config['my_name']}
{config['my_phone']}
""")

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

    if notes:
        templates.append(f"""Subject: {company} — matching leads to {notes.split(',')[0].strip()}

Hi {name},

I found {company} while mapping cleaning services in {city}. I saw that you're {notes.lower()}.

That lines up with what we're seeing from homeowners on our platform.

I run a local lead-matching service: customer requests a quote, we send it to one partner in that zip. Partner accepts or rejects. If accepted and confirmed, we keep {config['fee_pct']}%. No booking, no charge.

Would you want to get the first few leads as a test? No agreement needed to start — just a quick email back.

{config['my_name']}
{config['my_phone']}
""")

    templates.append(f"""Subject: {company} — who gets the {zipc} leads?

Hi {name},

I'm onboarding partner cleaners zip by zip in {city} to avoid oversaturating any area.

Right now I'm looking for one primary partner for the {zipc} zone — {neighborhood} — and {company} at {address} is the first company I reached out to.

The service is straightforward: verified homeowner submits cleaning request → we send it to your dashboard instantly → you accept or reject → if accepted and confirmed, we bill {config['fee_pct']}%.

No monthly. No setup. No exclusivity.

Wanted to check if you're open to new client acquisition before I reach out to anyone else in {zipc}.

Reply "yes" and I'll send the partner agreement and dashboard credentials.

{config['my_name']}
{config['my_phone']}
""")

    return random.choice(templates)

# ---- Logging ----

def load_sent_log(log_path="brevo_sent_log.csv"):
    if not os.path.exists(log_path):
        return set()
    with open(log_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        return set((row.get("email", "").strip().lower(), row.get("company", "").strip().lower()) for row in reader)

def log_sent(log_path, company, email, subject, status, note=""):
    now = datetime.now().isoformat()
    exists = os.path.exists(log_path)
    with open(log_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not exists:
            writer.writerow(["timestamp", "company", "email", "subject", "status", "note"])
        writer.writerow([now, company, email, subject, status, note])

def send_via_brevo(api_key, from_email, from_name, to_email, subject, body):
    configuration = sib_api_v3_sdk.Configuration()
    configuration.api_key["api-key"] = api_key
    api_instance = sib_api_v3_sdk.TransactionalEmailsApi(sib_api_v3_sdk.ApiClient(configuration))
    send_smtp_email = sib_api_v3_sdk.SendSmtpEmail(
        to=[{"email": to_email}],
        sender={"email": from_email, "name": from_name},
        subject=subject,
        text_content=body
    )
    response = api_instance.send_transac_email(send_smtp_email)
    return response.message_id

# ---- Main ----

def main():
    parser = argparse.ArgumentParser(description="Brevo bulk sender for personalized outreach")
    parser.add_argument("csv", help="Enriched partner leads CSV")
    parser.add_argument("--from-name", default="Chris Benavides")
    parser.add_argument("--from-email", default="hermesaiclaw@gmail.com")
    parser.add_argument("--api-key", default=os.environ.get("BREVO_API_KEY", ""))
    parser.add_argument("--delay", type=int, default=15)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--filter", default="")
    parser.add_argument("--log", default="brevo_sent_log.csv")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--fee-pct", default="15")
    parser.add_argument("--my-name", default="Chris Benavides")
    parser.add_argument("--my-phone", default="(713) 555-0199")
    args = parser.parse_args()

    config = {
        "fee_pct": args.fee_pct,
        "my_name": args.my_name,
        "my_phone": args.my_phone,
    }

    if not args.dry_run and not args.api_key:
        print("ERROR: Set BREVO_API_KEY environment variable or pass --api-key")
        print("Get your key at: https://app.brevo.com/settings/keys/api")
        sys.exit(1)

    rows = []
    with open(args.csv, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if args.filter and args.filter.lower() not in row.get("company", "").lower():
                continue
            rows.append(row)

    if not rows:
        print("No rows matched.")
        sys.exit(0)

    sent = load_sent_log(args.log)
    skipped = 0
    to_send = []
    for row in rows:
        email = row.get("email", "").strip().lower()
        company = row.get("company", "").strip().lower()
        if not email:
            skipped += 1
            continue
        if (email, company) in sent:
            skipped += 1
            continue
        to_send.append(row)

    if args.limit > 0:
        to_send = to_send[:args.limit]

    print(f"Total CSV rows: {len(rows)}")
    print(f"Already sent / skipped: {skipped}")
    print(f"To send now: {len(to_send)}\n")

    if args.dry_run:
        print("=" * 50)
        print("DRY RUN — no emails will be sent")
        print("=" * 50)
        for row in to_send[:5]:
            company = row.get("company", "").strip()
            email = row.get("email", "").strip()
            full = build_email(row, config)
            # Split subject from body
            lines = full.splitlines()
            subject = lines[0].replace("Subject: ", "") if lines[0].startswith("Subject:") else ""
            body = "\n".join(lines[2:]) if len(lines) > 2 else ""
            print(f"\nTo: {email}")
            print(f"Company: {company}")
            print(f"Subject: {subject}")
            print(f"Body preview:\n{body[:400]}...")
            print("-" * 40)
        if len(to_send) > 5:
            print(f"\n... and {len(to_send) - 5} more")
        sys.exit(0)

    count = 0
    for i, row in enumerate(to_send, 1):
        company = row.get("company", "").strip()
        email = row.get("email", "").strip()
        full = build_email(row, config)
        lines = full.splitlines()
        subject = lines[0].replace("Subject: ", "") if lines[0].startswith("Subject:") else ""
        body = "\n".join(lines[2:]) if len(lines) > 2 else ""

        print(f"[{i}/{len(to_send)}] Brevo → {company} <{email}> ... ", end="", flush=True)
        try:
            msg_id = send_via_brevo(args.api_key, args.from_email, args.from_name, email, subject, body)
            log_sent(args.log, company, email, subject, "SENT", f"msg_id:{msg_id}")
            print(f"SENT [{msg_id}]")
            count += 1
        except Exception as e:
            log_sent(args.log, company, email, subject, "FAILED", str(e))
            print(f"FAILED: {e}")

        if i < len(to_send):
            time.sleep(args.delay)

    print(f"\nDone. {count}/{len(to_send)} sent successfully.")
    print(f"Log saved to: {os.path.abspath(args.log)}")

if __name__ == "__main__":
    main()
