#!/usr/bin/env python3
"""
partner_mail_merge.py

Generates personalized outreach emails from a CSV of maid company leads.

Usage:
  python3 partner_mail_merge.py partner_leads.csv --template cold_email_v1_no_nonsense --output ./outreach_emails/

CSV columns (required): name, company, city, zip, email
Optional columns: phone, website, notes

Templates available in partner_outreach_print.py — this script references the
corresponding template keys below.
"""
import argparse
import csv
import os
import re
import sys
from pathlib import Path

# Templates embedded so the script is self-contained
TEMPLATES = {
    "cold_email_v1_no_nonsense": """Subject: Referral Stream — Pay Only When You Book

Hi {name},

I run a local client-matching service for cleaning companies in {city}.
We send you qualified residential cleaning leads. You pay only when a lead hires you.

How it works:
- Customer requests a quote through our platform
- We route it to you instantly
- If you accept the job, we keep a {fee_pct}% fee off the job total
- If you decline, you pay nothing

No monthly charges, no upfront costs, no exclusivity lock.

Are you open to taking on more recurring clients in {city}?

Reply here and I'll send the partner agreement.

Best,
{my_name}
{my_phone}
""",
    "cold_email_v2_social_proof": """Subject: Quick Question — More Jobs in {city}?

Hi {name},

We refer vetted homeowners to cleaning businesses in {city}.
Our current partners see a {booking_low}%-{booking_high}% booking rate off the leads we send.

You decide which jobs to accept. We only keep a {fee_pct}% fee after the client confirms with you.

What I'd need to start sending you leads today:
- Service area (zip codes)
- Minimum job size you accept
- Preferred timing

Want me to add you to the network? Reply "Yes" and I'll send the details.

{my_name}
{my_phone}
""",
    "follow_up_day_3": """Subject: Re: Referral Stream — Pay Only When You Book

Hi {name},

Following up on my note below.

If capacity is the blocker — that's exactly why this model works.
We send leads in real time. You accept what you can handle.

If you're not looking for more work right now, no worries. Let me know and I'll pause outreach for your area.

{my_name}
""",
    "follow_up_day_7": """Subject: Last call — referral partner slots in {city}

Hi {name},

We cap referral partners by zip code so leads don't get diluted.
In {city} we have {total_slots} slots and {filled_slots} are already taken.

Wanted to give you one last heads-up before I close {zip}.

If you're interested: reply with your best number and I'll onboard you today.

{my_name}
{my_phone}
""",
    "warm_response_to_yes": """Subject: Next Step — Partner Onboarding

Hi {name},

Great — here's how we onboard new partners today:

1. Sign a simple lead-referral agreement (attached)
2. Send us your:
   - Service area zip codes
   - Hourly / flat rate pricing
   - Minimum job size
   - Preferred lead timing (same-day, next-day, weekly batch)
3. We give you a private partner dashboard link + API key
4. Leads start flowing immediately

Typical partner profile:
- Residential recurring cleans, move-in/out, deep cleans
- {city} metro area
- Insured and background-checked crews
- Response time under 15 minutes for new leads
- Booking rate target: {booking_low}%-{booking_high}%

The fee is {fee_pct}% per confirmed booking. We auto-deduct. You get a monthly statement.

Ready to start? Reply and I'll send the agreement.

{my_name}
""",
    "linkedin_dm": """Subject: {city} cleaning demand is up — want the overflow?

{name}, quick note — we route verified cleaning job requests to local pros in {city}.

- You only pay when you accept a lead
- No monthly fee
- We handle the marketing; you handle the clean

Want me to send the partner details?

{my_name}
{my_phone}
""",
    "sms_variant": """Hi {name} — I match homeowners to cleaning services in {city}. You get verified leads, pay only when you accept. Interested? I'll send details. — {my_name}
""",
}

def slugify(s):
    return re.sub(r"[^\w]+", "_", s).strip("_").lower()

def generate(csv_path, template_key, output_dir, config):
    tpl = TEMPLATES.get(template_key)
    if not tpl:
        print(f"Template '{template_key}' not found. Available: {', '.join(TEMPLATES.keys())}")
        sys.exit(1)

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    written = []
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            d = {
                "name": row.get("name", "").strip(),
                "company": row.get("company", "").strip(),
                "city": row.get("city", "").strip(),
                "zip": row.get("zip", "").strip(),
                "email": row.get("email", "").strip(),
                "phone": row.get("phone", "").strip(),
                "website": row.get("website", "").strip(),
                "notes": row.get("notes", "").strip(),
                **config,
            }
            body = tpl.format(**d)
            safe_name = slugify(d["company"] or d["name"] or "contact")
            fname = out / f"{safe_name}_{template_key}.txt"
            with open(fname, "w", encoding="utf-8") as of:
                of.write(body)
            written.append((d["company"], str(fname)))

    print(f"Generated {len(written)} personalized emails in {out.resolve()}\n")
    for company, path in written[:5]:
        print(f"  {company}: {path}")
    if len(written) > 5:
        print(f"  ... and {len(written)-5} more")

def main():
    parser = argparse.ArgumentParser(description="Generate personalized partner outreach emails")
    parser.add_argument("csv", help="Path to partner leads CSV")
    parser.add_argument("--template", default="cold_email_v1_no_nonsense", choices=list(TEMPLATES.keys()))
    parser.add_argument("--output", default="./outreach_emails")
    parser.add_argument("--fee-pct", default="15", help="Your commission percentage (e.g., 15)")
    parser.add_argument("--my-name", default="[Your Name]")
    parser.add_argument("--my-phone", default="[Your Phone]")
    parser.add_argument("--booking-low", default="25")
    parser.add_argument("--booking-high", default="40")
    parser.add_argument("--total-slots", default="8")
    parser.add_argument("--filled-slots", default="5")
    args = parser.parse_args()

    config = {
        "fee_pct": args.fee_pct,
        "my_name": args.my_name,
        "my_phone": args.my_phone,
        "booking_low": args.booking_low,
        "booking_high": args.booking_high,
        "total_slots": args.total_slots,
        "filled_slots": args.filled_slots,
    }
    generate(args.csv, args.template, args.output, config)

if __name__ == "__main__":
    main()
