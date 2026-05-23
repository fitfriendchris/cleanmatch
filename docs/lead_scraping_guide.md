# How to Find Maid Company Contact Info (Scraping Guide)

---

## Method 1: Google Maps (Free, No Coding)

1. Go to [Google Maps](https://maps.google.com)
2. Search: `"house cleaning" OR "maid service" near Houston, TX`
3. Businesses listed have **name, address, phone, website, hours**
4. **Extract:**
   - Click each business → copy name, phone, website
   - Use [Instant Data Scraper](https://chrome.google.com/webstore/detail/instant-data-scraper/ofaokhiedbohofenmaaadoohpgjdoojb) Chrome extension to auto-detect and export the list to CSV

**Tip:** Sort by "Open Now" to find active businesses.

---

## Method 2: Yelp Business Search

1. Go to [Yelp](https://www.yelp.com) → search "House Cleaning" in your city
2. Each listing shows:
   - Business name
   - Phone number
   - Website link
   - Service area / neighborhoods
3. **Bulk extract:** Use Instant Data Scraper or manually copy first 2 pages (≈20 leads)

**Advanced:** Yelp has a hidden API. If you have a developer account, you can query:
```bash
curl "https://api.yelp.com/v3/businesses/search?location=Houston,TX&categories=homecleaning&limit=50" \
  -H "Authorization: Bearer YOUR_API_KEY"
```

---

## Method 3: Angi (formerly Angie's List)

1. Go to [angi.com](https://www.angi.com) → "House Cleaning"
2. Enter zip code.
3. Lists show **company name, rating, review count, phone**
4. Click through to get email (often visible) or use contact form.

---

## Method 4: Facebook Local Groups + Marketplace

1. Search Facebook for `"maid service" [city]`
2. Many individual cleaners and small companies post services here.
3. Message them directly via Facebook Messenger.
4. **Pro:** Response rate on Facebook is often higher than email.

---

## Method 5: Buy Lead Lists (Paid)

| Source | Cost | Notes |
|--------|------|-------|
| [UpLead](https://uplead.com) | ~$0.05/contact | Filter by SIC code 7349 (Building Cleaning) |
| [Apollo.io](https://apollo.io) | Free tier 50/mo | Search "maid service" or "cleaning service" by city |
| [D7 Lead Finder](https://d7leadfinder.com) | One-time purchase | Scrapes GMB data by city + category |
| [LocalScraper](https://localscraper.com) | Desktop app | Scrapes Google Maps, Yelp, Yellow Pages bulk |

---

## Method 6: LinkedIn Sales Navigator

1. Search: `"owner" AND "cleaning service" AND "[city]"`
2. Filter by company size 1-10 employees.
3. Connect with note: `"Hi [Name], I refer verified cleaning leads in [City]. Want to chat?"`
4. **Conversion:** ~15-25% if note is specific.

---

## Quick Workflow (30 min/day)

1. **Find:** Google Maps search → Instant Data Scraper → export CSV
2. **Clean:** Open in Google Sheets, dedupe by phone number
3. **Enrich:** Use [Hunter.io](https://hunter.io) Chrome extension to guess emails from websites
4. **Merge:** Save as `partner_leads.csv` in the format required by `partner_mail_merge.py`
5. **Send:** Run mail merge to generate personalized emails
6. **Track:** Update status in outreach tracker

---

## Expected Numbers

| Step | Rate |
|------|------|
| Emails sent | 50/day |
| Open rate | 40-50% |
| Reply rate | 8-12% |
| "Yes" or "Tell me more" | 3-5% |
| Partners onboarded | ~2-5 per 100 cold emails |

**Target:** 20 partners = ~400-600 emails sent. At 50/day, that's 8-12 days of outreach.

---

## CSV Format for Mail Merge

Required columns (in this order):

```
name,company,city,zip,email,phone,website,notes
```

Example:
```
name,company,city,zip,email,phone,website,notes
Sarah Johnson,Sparkle Cleaners,Houston,77001,sarah@sparklecleaners.com,713-555-0101,sparklecleaners.com,Recurring residential
Mike Torres,Top Tier Maids,Houston,77002,mike@toptiermaids.com,713-555-0102,toptiermaids.com,Move-in/out specialist
```

Save as UTF-8 CSV and run:
```bash
python3 partner_mail_merge.py partner_leads.csv --template cold_email_v1_no_nonsense --fee-pct 15 --my-name "Your Name" --my-phone "(555) 123-4567"
```
