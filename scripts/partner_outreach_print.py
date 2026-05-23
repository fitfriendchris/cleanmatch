#!/usr/bin/env python3
"""
Partner Outreach Script Generator
Prints all recruiting scripts ready to copy-paste into emails.
Edit the [bracketed] sections with your name / company / terms.
Usage: python3 partner_outreach_print.py
"""

SCRIPTS = {

"cold_email_v1_no_nonsense": """Subject: Referral Stream — Pay Only When You Book

Hi [Owner Name],

I run a local client-matching service for cleaning companies in [City].
We send you qualified residential cleaning leads. You pay only when a lead hires you.

How it works:
- Customer requests a quote through our platform
- We route it to you instantly
- If you accept the job, we keep a [X]% fee off the job total
- If you decline, you pay nothing

No monthly charges, no upfront costs, no exclusivity lock.

Are you open to taking on more recurring clients in [City]?

Reply here or book a 5-minute call: [Calendar Link].

Best,
[Your Name]
[Phone]
""",

"cold_email_v2_social_proof": """Subject: Quick Question — More Jobs in [City]?

Hi [Owner Name],

We refer vetted homeowners to cleaning businesses in [City].
Our current partners see a [X]%-[Y]% booking rate off the leads we send.

You decide which jobs to accept. We only keep a [Z]% fee after the client confirms with you.

What I'd need to start sending you leads today:
- Service area (zip codes)
- Minimum job size you accept
- Preferred timing

Want me to add you to the network? Reply "Yes" and I'll send the details.

[Your Name]
[Phone]
""",

"follow_up_day_3": """Subject: Re: Referral Stream — Pay Only When You Book

Hi [Owner Name],

Following up on my note below.

If capacity is the blocker — that's exactly why this model works.
We send leads in real time. You accept what you can handle.

If you're not looking for more work right now, no worries. Let me know and I'll pause outreach for your area.

[Your Name]
""",

"follow_up_day_7": """Subject: Last call — referral partner slots in [City]

Hi [Owner Name],

We cap referral partners by zip code so leads don't get diluted.
In [City] we have [N] slots and [M] are already taken.

Wanted to give you one last heads-up before I close [Your Zip Code Area].

If you're interested: reply with your best number and I'll onboard you today.

[Your Name]
[Phone]
""",

"warm_response_to_yes": """Subject: Next Step — Partner Onboarding

Hi [Owner Name],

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
- [City] metro area
- Insured and background-checked crews
- Response time under 15 minutes for new leads

The fee is [X]% per confirmed booking. We auto-deduct. You get a monthly statement.

Ready to start? Reply and I'll send the agreement.

[Your Name]
""",

"phone_call_script": """PARTNER RECRUITING PHONE SCRIPT

Opening (10 sec):
"Hi [Owner Name], this is [Your Name] from [Company]. We refer verified cleaning leads to local cleaning businesses in [City]. Do you have 90 seconds?"

[If yes]

Discovery (30 sec):
- "What's your biggest way you get customers right now?"
- "Do you ever turn down jobs because the timing doesn't work, or because you're fully booked?"
- "If I sent you a homeowner tomorrow looking for a [deep clean / weekly recurring] in [zip], what would you charge?"

Pitch (30 sec):
"We build digital funnels — SEO, paid ads, local partnerships — to collect homeowners actively looking for a cleaner. When someone submits a quote, we send it straight to partner companies like yours. You see the request instantly. If you want it, click accept. If not, click reject and owe nothing. We only bill when you accept and confirm the job. The fee is [X]%."

Objection: "I already have referrals."
"That's actually ideal — this won't replace your existing pipeline, it fills gaps. Weekend moves, seasonal surges, last-minute cancellations. Peak capacity protection."

Objection: "Sounds expensive."
"It's zero risk. No monthly fee, no setup cost, no minimum. If a lead doesn't convert, you pay zero. Compare that to Yelp or Thumbtack where you pay per click whether they hire you or not."

Close (20 sec):
"I can activate you in the next 10 minutes. What's the best email to send the partner agreement and your private dashboard?"

[Collect email, send agreement immediately.]
""",

"linkedin_dm": """Subject: [City] cleaning demand is up — want the overflow?

[Owner Name], quick note — we route verified cleaning job requests to local pros in [City].

- You only pay when you accept a lead
- No monthly fee
- We handle the marketing; you handle the clean

Want me to send the partner details?

[Your Name]
[LinkedIn Profile URL]
""",

"sms_variant": """Hi [Owner Name] — I match homeowners to cleaning services in [City]. You get verified leads, pay only when you accept. Interested? I'll send details. — [Your Name]
""",

}

if __name__ == "__main__":
    for name, body in SCRIPTS.items():
        print(f"\n{'='*60}")
        print(f"  SCRIPT: {name.replace('_', ' ').title()}")
        print("="*60)
        print(body)
