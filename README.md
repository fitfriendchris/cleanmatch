
# CleanMatch  Lead Marketplace for Maid Services

## How It Works
1. Customer fills out quote form on landing page (zip, bedrooms, service type)
2. Matcher scores active partners in coverage area by price + rating
3. Customer picks best match and clicks Book
4. System holds $25 on their card (Stripe manual capture)
5. Lead is routed to partner via webhook + email
6. Partner accepts/rejects within 5 minutes via dashboard endpoint
7. If accepted: capture the $25 fee. If rejected: void the hold.
8. CRM auto-follow-up sequence runs (email + SMS)

## Fee Model
- You charge partners per lead: flat fee (default $25) or percent
- Stripe holds funds on customer booking  partner must accept to capture
- If partner rejects: hold released, partner pays $0 (quality incentive)

## Deploy
```bash
cd maid-lead-marketplace
supabase link --project-ref YOUR_PROJECT_REF
supabase db push
supabase functions deploy
vercel --prod
```

## DB Tables
- `partners`  maid services in network
- `leads`  customer submissions
- `matches`  scored link between lead + partner
- `payments`  fee tracking
- `touchpoints`  CRM sequence steps

## Edge Functions
| Function | Purpose |
|----------|---------|
| `quote` | Accept lead, score partners, return matches |
| `book-routing` | Stripe auth hold, route lead, queue CRM |
| `capture` | Partner accepts/rejects + capture/release |
| `partner-leads` | Partner dashboard data |
| `stripe-webhook` | Payment confirmation tracking |
| `crm-automation` | Scheduled email/SMS dispatch |

## Environment Variables
Copy `.env.example` to `.env` and fill in keys.
