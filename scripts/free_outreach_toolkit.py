#!/usr/bin/env python3
"""
free_outreach_toolkit.py

Multi-channel outbound using ONLY free methods. Chains together:
1. Cold call scripts (phone numbers from CSV)
2. WhatsApp click-to-chat links (no API cost, free to send)
3. Instagram DM automation via browser (not API-dependent)
4. Facebook page scraper -- extract phone/email from business pages

Usage:
  # Generate call scripts + WhatsApp links for all Houston partners
  python3 free_outreach_toolkit.py partner_leads_houston.csv --mode all --output ./outreach_pack

  # Just phone scripts
  python3 free_outreach_toolkit.py partner_leads_houston.csv --mode call --output ./call_scripts

  # Just WhatsApp links (click to open chat in browser)
  python3 free_outreach_toolkit.py partner_leads_houston.csv --mode whatsapp --output ./whatsapp_links
"""
import argparse
import csv
import os
import re
import urllib.parse
from pathlib import Path

def generate_call_script(row, config):
    company = row.get("company", "").strip()
    name = row.get("name", "").strip() or "there"
    services = row.get("services", "").strip()
    address = row.get("address", "").strip()
    reviews = row.get("reviews", "").strip()
    notes = row.get("notes", "").strip()
    svc_first = services.split("+")[0].strip().lower() if services else "deep clean"
    
    script = f"""PHONE CALL SCRIPT -- {company}
==================================================

OPENING (10 sec):
\"Hi {name}, this is {config['my_name']} from CleanMatch Houston. We send verified cleaning leads to local maid services in the Houston area. Do you have 60 seconds?\"

[If yes]

DISCOVERY (30 sec):
- \"What is your biggest way you get customers right now?\"
- \"Do you ever turn down jobs because the timing does not work?\"
- \"If I sent you a homeowner tomorrow looking for a {svc_first} in your area, what would you charge?\"

PITCH (30 sec):
\"We build digital funnels -- SEO, local ads, partner referrals -- to collect homeowners actively looking for a cleaner. When someone submits a quote, we send it straight to partner companies like yours. You see the request instantly. If you want it, click accept. If not, click reject. We only bill when you accept and confirm the job. The fee is {config['fee_pct']}%.\"

OBJECTIONS:
\"I already have Yelp\" --> \"Does Yelp send you leads only when they are ready to book? We send qualified, immediate requests.\"
\"{config['fee_pct']}% sounds high\" --> \"It is zero risk. No monthly, no setup. Compare to Thumbtack where you pay per lead -- booked or not.\"

CLOSE (15 sec):
\"I can activate you in 5 minutes. I will send the partner agreement to your email and give you dashboard access. Sound good?\"

FOLLOW-UP TEXT (if they say \"call me back\"):
\"Hey {name}, {config['my_name']} from CleanMatch. As discussed -- partner agreement attached. Reply YES and I will activate your dashboard today. {config['my_phone']}\"
"""
    return script

def generate_whatsapp_link(row, config):
    """Generate wa.me link -- completely free, opens WhatsApp chat."""
    phone = row.get("phone", "").strip()
    name = row.get("name", "").strip() or "there"
    company = row.get("company", "").strip()
    
    if not phone:
        return None
    
    # Clean phone: remove non-digits, ensure US country code
    digits = re.sub(r"[^\d]", "", phone)
    if not digits.startswith("1") and len(digits) == 10:
        digits = "1" + digits
    elif len(digits) == 11 and digits.startswith("1"):
        digits = digits  # Already US format
    else:
        return None
    
    message = f"""Hi {name}, this is {config['my_name']} from CleanMatch Houston. We send qualified cleaning leads to top local services like {company}. Pay only when you book. I am currently looking for one partner in your zip -- would you want me to route the first lead to you as a test? No agreement or fee needed to start."""
    
    encoded_msg = urllib.parse.quote(message)
    link = f"https://wa.me/{digits}?text={encoded_msg}"
    
    return f"""WhatsApp Direct Link -- {company}
==================================================
Phone: {phone}
Cleaned: +{digits}
Click to open WhatsApp: {link}

Pre-written message ready to send:
{message}
"""

def generate_instagram_dm_template(row, config):
    company = row.get("company", "").strip()
    name = row.get("name", "").strip() or "there"
    services = row.get("services", "").strip()
    
    return f"""Instagram DM Template -- {company}
==================================================

Message (280 chars max for IG):
\"Hey {name}! I run a lead-matching service that sends verified cleaning requests to local pros in Houston. Customers book --> you accept/reject --> we bill {config['fee_pct']}% only on confirmed jobs. Interested in getting the first lead this week? -Chris\"

Alternative (short):
\"Hi {name}, CleanMatch sends cleaning leads to Houston pros like {company}. Zero monthly fee. I want {company} to get the first matched zip code. Quick call? -Chris\"

Instagram Handle Search:
1. Go to instagram.com
2. Search: @{company.replace(' ', '').replace('&', '').lower()} or @{company.split()[0].lower()}houston
3. Check if they have a business profile with phone/email in bio
4. Send DM or click phone/email from bio
"""

def generate_facebook_scraper(row, config):
    company = row.get("company", "").strip()
    return f"""Facebook Scraper Guide -- {company}
==================================================

1. Go to facebook.com
2. Search: \"{company} Houston\"
3. Visit business page --> About tab
4. Extract:
   - Email: often listed under \"Contact Info\"
   - Phone: listed under \"Contact Info\"
   - Website: linked website
   - Hours: shows if actively managed
   - Messages: can send FB Messenger DM for free

5. If no email/phone, send FB Messenger DM:
\"Hi! I am building a lead-referral network for Houston cleaning companies. We send you verified leads -- you pay only when you book. Want me to send the partner info? -Chris\"
"""

def main():
    parser = argparse.ArgumentParser(description="Free outreach toolkit")
    parser.add_argument("csv", help="Partner leads CSV")
    parser.add_argument("--mode", choices=["all", "call", "whatsapp", "instagram", "facebook"], default="all")
    parser.add_argument("--output", default="./outreach_pack")
    parser.add_argument("--fee-pct", default="15")
    parser.add_argument("--my-name", default="Chris Benavides")
    parser.add_argument("--my-phone", default="(713) 555-0199")
    args = parser.parse_args()

    config = {"fee_pct": args.fee_pct, "my_name": args.my_name, "my_phone": args.my_phone}
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    with open(args.csv, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))

    counts = {"call": 0, "whatsapp": 0, "instagram": 0, "facebook": 0}
    
    for row in rows:
        company = row.get("company", "").strip()
        if not company:
            continue
        safe = re.sub(r"[^\w]", "_", company).strip("_").lower()
        
        if args.mode in ("all", "call"):
            script = generate_call_script(row, config)
            with open(out / f"{safe}_call.txt", "w") as f:
                f.write(script)
            counts["call"] += 1
        
        if args.mode in ("all", "whatsapp"):
            wa = generate_whatsapp_link(row, config)
            if wa:
                with open(out / f"{safe}_whatsapp.txt", "w") as f:
                    f.write(wa)
                counts["whatsapp"] += 1
        
        if args.mode in ("all", "instagram"):
            ig = generate_instagram_dm_template(row, config)
            with open(out / f"{safe}_instagram.txt", "w") as f:
                f.write(ig)
            counts["instagram"] += 1
        
        if args.mode in ("all", "facebook"):
            fb = generate_facebook_scraper(row, config)
            with open(out / f"{safe}_facebook.txt", "w") as f:
                f.write(fb)
            counts["facebook"] += 1

    print(f"Generated {sum(counts.values())} outreach files in {out}\n")
    for k, v in counts.items():
        if v > 0:
            print(f"  {k}: {v}")
    print(f"\nOpen {out}/ to browse all files.")
    print(f"\nTo send WhatsApp messages:")
    print(f"  1. Open each _whatsapp.txt file")
    print(f"  2. Click the wa.me link -- opens WhatsApp Web/Mobile")
    print(f"  3. Send the pre-written message (already filled in)")

if __name__ == "__main__":
    main()
