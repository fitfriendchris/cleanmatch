#!/usr/bin/env python3
"""
gmail_bulk_sender.py

Reads partner_leads_personalized.csv and sends hyper-personalized emails via Gmail SMTP.
Each email is generated on-the-fly from the CSV row so you never have stale files.

Setup:
1. Enable 2FA on your Gmail account
2. Generate an App Password at https://myaccount.google.com/apppasswords
3. Export env vars:
     export GMAIL_USER="you@gmail.com"
     export GMAIL_APP_PASSWORD="xxxx xxxx xxxx xxxx"

Usage:
  # Dry run — preview first 3 emails without sending
  python3 gmail_bulk_sender.py partner_leads_personalized.csv --dry-run --limit 3

  # Live send — up to 50 emails, 10-second delays, log to sent_log.csv
  python3 gmail_bulk_sender.py partner_leads_personalized.csv --limit 50 --delay 10

  # Resume after partial send — skips already-logged emails
  python3 gmail_bulk_sender.py partner_leads_personalized.csv --delay 10

  # Filter by company name substring
  python3 gmail_bulk_sender.py partner_leads_personalized.csv --filter "sparkle" --limit 1 --dry-run
"""
import argparse
import csv
import os
import random
import re
import smtplib
import sys
import time
from datetime import datetime
from email.mime.text import MIMEText
from email.utils import formataddr
from pathlib import Path

random.seed(42)

# ---- Email body engine (mirrors hyper_personalized.py inline) ----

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
    # If name is blank, try extracting first name from email or use generic
    if not name and row.get("email"):
        email_prefix = row["email"].split("@")[0]
        # Remove common prefixes like info, support, hello, jobs, reservations
        if email_prefix in ["info", "support", "hello", "hi", "contact", "jobs", "reservations", "help"]:
            email_name = ""
        else:
            # Take first part before dot if first.last format
            email_name = email_prefix.split(".")[0].title()
        # Try extracting from email, else leave blank for generic greeting
        if email_name and len(email_name) > 2:
            name = email_name
    # Final fallback: generic if still blank
    if not name:
        name = "there"  # Generic but warm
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

# ---- SMTP + logging ----

def load_sent_log(log_path):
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

def parse_email(full_text):
    lines = full_text.splitlines()
    subject = ""
    body = []
    in_body = False
    for line in lines:
        if line.strip().startswith("Subject:") and not in_body:
            subject = line.strip()[len("Subject:"):].strip()
        elif in_body:
            body.append(line)
        elif line.strip() == "":
            in_body = True
    return subject, "\n".join(body)

def send_email(smtp, from_addr, from_name, to_email, subject, body):
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, from_addr))
    msg["To"] = to_email
    smtp.sendmail(from_addr, [to_email], msg.as_string())

def main():
    parser = argparse.ArgumentParser(description="Gmail bulk sender with hyper-personalized outreach")
    parser.add_argument("csv", help="Enriched partner leads CSV")
    parser.add_argument("--from-name", default="Chris Benavides")
    parser.add_argument("--from-email", default=os.environ.get("GMAIL_USER", ""))
    parser.add_argument("--password", default=os.environ.get("GMAIL_APP_PASSWORD", ""))
    parser.add_argument("--delay", type=int, default=8)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--filter", default="", help="Only send rows where company matches this string")
    parser.add_argument("--log", default="sent_log.csv")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--fee-pct", default="15")
    parser.add_argument("--my-name", default="[Your Name]")
    parser.add_argument("--my-phone", default="[Your Phone]")
    args = parser.parse_args()

    if not args.from_email or not args.password:
        if args.dry_run:
            pass  # Credentials not needed for preview
        else:
            print("ERROR: Set GMAIL_USER and GMAIL_APP_PASSWORD as environment variables")
            print("       OR pass --from-email and --password")
            print("\nHow to get an app password:")
            print("  1. Enable 2FA on your Gmail account")
            print("  2. Visit https://myaccount.google.com/apppasswords")
            print("  3. Select 'Mail' + 'Mac' (or 'Other') and copy the 16-char password")
            sys.exit(1)

    config = {
        "fee_pct": args.fee_pct,
        "my_name": args.my_name,
        "my_phone": args.my_phone,
    }

    rows = []
    with open(args.csv, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            if args.filter and args.filter.lower() not in row.get("company", "").lower():
                continue
            rows.append(row)

    if not rows:
        print("No rows matched filter.")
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
        for row in to_send[:3]:
            company = row.get("company", "").strip()
            email = row.get("email", "").strip()
            full = build_email(row, config)
            subject, body = parse_email(full)
            print(f"\nTo: {email}")
            print(f"Company: {company}")
            print(f"Subject: {subject}")
            print(f"Body preview (first 400 chars):\n{body[:400]}...")
            print("-" * 40)
        if len(to_send) > 3:
            print(f"\n... and {len(to_send) - 3} more")
        sys.exit(0)

    smtp = None
    try:
        print(f"Connecting to smtp.gmail.com:587 as {args.from_email} ...")
        smtp = smtplib.SMTP("smtp.gmail.com", 587)
        smtp.starttls()
        smtp.login(args.from_email, args.password)
        print("Connected.\n")

        for i, row in enumerate(to_send, 1):
            company = row.get("company", "").strip()
            email = row.get("email", "").strip()
            full = build_email(row, config)
            subject, body = parse_email(full)

            print(f"[{i}/{len(to_send)}] Sending to {company} <{email}> ... ", end="", flush=True)
            try:
                send_email(smtp, args.from_email, args.from_name, email, subject, body)
                log_sent(args.log, company, email, subject, "SENT")
                print("SENT")
            except Exception as e:
                log_sent(args.log, company, email, subject, "FAILED", str(e))
                print(f"FAILED: {e}")

            if i < len(to_send):
                time.sleep(args.delay)

    finally:
        if smtp:
            smtp.quit()
            print("\nSMTP session closed.")

if __name__ == "__main__":
    main()
