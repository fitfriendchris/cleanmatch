#!/usr/bin/env python3
"""
cascade_pipeline.py

Fully automated pipeline that executes every step in sequence.
When Step 1 finishes, it automatically moves to Step 2, and so on.
All free/cheap methods are tried first.

STEPS:
1. Start FastAPI marketplace server (free, localhost)
2. Generate all outreach materials (call scripts, WhatsApp links, Instagram/Facebook templates)
3. Run Brevo email warm-up (free 300/day tier)
4. If Brevo daily limit hit, fallback: WhatsApp click-to-chat (free)
5. If WhatsApp exhausted, fallback: Instagram/Facebook DM (free)
6. If all channels exhausted, schedule next run

Usage:
  # Run full pipeline immediately
  python3 cascade_pipeline.py --run-now

  # Dry run (simulate, no emails sent)
  python3 cascade_pipeline.py --dry-run

  # Setup cron for automated daily execution
  python3 cascade_pipeline.py --install-cron

  # Just start server
  python3 cascade_pipeline.py --step 1

  # Resume from step where last run stopped
  python3 cascade_pipeline.py --resume
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_DIR = os.path.expanduser("~/Documents/Claude/Projects/maid-lead-marketplace")
STATE_FILE = os.path.join(PROJECT_DIR, ".pipeline_state.json")
CSV_FILE = os.path.join(PROJECT_DIR, "scripts", "partner_leads_houston.csv")
REQUIREMENTS = os.path.join(PROJECT_DIR, "requirements.txt")

def log(msg):
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"[{now}] {msg}", flush=True)

def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE) as f:
            return json.load(f)
    return {}

def save_state(state):
    with open(STATE_FILE, "w") as f:
        json.dump(state, f, indent=2)

def run_cmd(cmd, cwd=PROJECT_DIR, timeout=300):
    log(f"RUN: {cmd}")
    try:
        result = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        if result.returncode != 0:
            log(f"ERROR (exit {result.returncode}): {result.stderr[:500]}")
            return None
        return result.stdout
    except subprocess.TimeoutExpired:
        log(f"TIMEOUT after {timeout}s: {cmd}")
        return None

def step_1_start_server():
    """Step 1: Start the FastAPI marketplace server."""
    log("=" * 60)
    log("STEP 1: FastAPI Marketplace Server")
    log("=" * 60)
    
    # Check if already running
    r = run_cmd("lsof -i :8000 | grep LISTEN")
    if r and "python" in r:
        log("Server already running on port 8000")
        return True
    
    # Ensure requirements
    log("Installing requirements...")
    run_cmd("/usr/bin/python3 -m pip install -r requirements.txt --quiet")
    
    # Fresh DB
    db_path = os.path.join(PROJECT_DIR, "data", "marketplace.db")
    if os.path.exists(db_path):
        os.remove(db_path)
        log("Cleared old database")
    
    # Start server in background
    log("Starting server...")
    proc = subprocess.Popen(
        ["/usr/bin/python3", os.path.join(PROJECT_DIR, "src", "main.py")],
        stdout=open(os.path.join(PROJECT_DIR, "logs", "server.log"), "w"),
        stderr=subprocess.STDOUT,
        cwd=PROJECT_DIR
    )
    
    # Wait for health
    for attempt in range(10):
        time.sleep(2)
        try:
            import urllib.request
            r = urllib.request.urlopen("http://localhost:8000/api/health", timeout=3)
            j = json.loads(r.read())
            if j.get("status") == "ok":
                log(f"Server UP. Health: {j}")
                return True
        except Exception:
            pass
    
    log("Server failed to start after 20 seconds")
    return False

def step_2_generate_outreach():
    """Step 2: Generate all outreach materials."""
    log("=" * 60)
    log("STEP 2: Generate Outreach Materials")
    log("=" * 60)
    
    if not os.path.exists(CSV_FILE):
        log(f"ERROR: CSV not found: {CSV_FILE}")
        return False
    
    out_dir = os.path.join(PROJECT_DIR, "scripts", "outreach_pack")
    
    # Generate all 4 channels
    cmd = f"/usr/bin/python3 {PROJECT_DIR}/scripts/free_outreach_toolkit.py {CSV_FILE} --mode all --output {out_dir} --fee-pct 15 --my-name 'Chris Benavides' --my-phone '(713) 555-0199'"
    result = run_cmd(cmd)
    if result:
        log("Outreach materials generated")
        # Count files
        count = len([f for f in os.listdir(out_dir) if f.endswith(".txt")]) if os.path.exists(out_dir) else 0
        log(f"Total outreach files: {count}")
        return True
    return False

def step_3_brevo_email(args):
    """Step 3: Send via Brevo free tier (300/day)."""
    log("=" * 60)
    log("STEP 3: Brevo Email Outreach")
    log("=" * 60)
    
    brevo_key = os.environ.get("BREVO_API_KEY", "")
    if not brevo_key:
        log("BREVO_API_KEY not set. Skipping Brevo step.")
        log("Get your key at: https://app.brevo.com/settings/keys/api")
        return "skipped"
    
    delay = args.delay
    limit = args.email_limit
    
    cmd = f"/usr/bin/python3 {PROJECT_DIR}/scripts/brevo_bulk_sender.py {CSV_FILE} --api-key {brevo_key} --delay {delay} --limit {limit} --log brevo_sent_log.csv"
    if args.dry_run:
        cmd += " --dry-run"
    
    result = run_cmd(cmd, timeout=600)
    if result:
        # Parse how many were sent
        sent = result.count("SENT [")
        failed = result.count("FAILED:")
        log(f"Brevo: {sent} sent, {failed} failed")
        
        if sent >= limit:
            log(f"Daily limit of {limit} reached")
            return "limit_hit"
        return "done"
    return "error"

def step_4_whatsapp_free():
    """Step 4: WhatsApp click-to-chat (completely free)."""
    log("=" * 60)
    log("STEP 4: WhatsApp Click-to-Chat")
    log("=" * 60)
    
    wa_dir = os.path.join(PROJECT_DIR, "scripts", "outreach_pack")
    if not os.path.exists(wa_dir):
        log("No outreach pack found. Skipping.")
        return False
    
    wa_files = [f for f in os.listdir(wa_dir) if f.endswith("_whatsapp.txt")]
    log(f"Found {len(wa_files)} WhatsApp links ready")
    log("These files contain clickable wa.me links")
    log("Open each file, click the link, send the pre-filled message")
    
    # Create a convenient summary
    summary_path = os.path.join(wa_dir, "WA_QUICK_LINKS.txt")
    with open(summary_path, "w") as out:
        out.write("WHATSAPP QUICK LINKS - Click to send\n")
        out.write("=" * 60 + "\n\n")
        for fn in sorted(wa_files):
            with open(os.path.join(wa_dir, fn)) as f:
                content = f.read()
            # Extract link
            for line in content.splitlines():
                if line.startswith("Click to open WhatsApp: "):
                    link = line.replace("Click to open WhatsApp: ", "").strip()
                    company = fn.replace("_whatsapp.txt", "").replace("_", " ").title()
                    out.write(f"{company}\n{link}\n\n")
                    break
    
    log(f"Quick links summary created: {summary_path}")
    log(f"Action needed: Open {summary_path} and click each link")
    return True

def step_5_social_media_dm():
    """Step 5: Instagram + Facebook DM templates."""
    log("=" * 60)
    log("STEP 5: Social Media DM Templates")
    log("=" * 60)
    
    ig_dir = os.path.join(PROJECT_DIR, "scripts", "outreach_pack")
    if not os.path.exists(ig_dir):
        log("No outreach pack found. Skipping.")
        return False
    
    ig_files = [f for f in os.listdir(ig_dir) if f.endswith("_instagram.txt")]
    fb_files = [f for f in os.listdir(ig_dir) if f.endswith("_facebook.txt")]
    
    log(f"Instagram templates: {len(ig_files)}")
    log(f"Facebook templates: {len(fb_files)}")
    
    # Create social media batch guide
    guide_path = os.path.join(ig_dir, "SOCIAL_DM_BATCH_GUIDE.txt")
    with open(guide_path, "w") as out:
        out.write("SOCIAL MEDIA DM BATCH GUIDE\n")
        out.write("=" * 60 + "\n\n")
        out.write("Strategy: Search each company on Instagram/Facebook, send DM\n\n")
        out.write("BATCH 1 (Week 1): Top 10 by review count\n")
        out.write("BATCH 2 (Week 2): Next 10\n")
        out.write("BATCH 3 (Week 3): Next 10\n")
        out.write("BATCH 4 (Week 4): Remaining\n\n")
        out.write("For each company:\n")
        out.write("1. Search: [company name] Houston Instagram\n")
        out.write("2. Visit profile, check for business info\n")
        out.write("3. Send DM using template from [company]_instagram.txt\n")
        out.write("4. If no Instagram, search Facebook page\n")
        out.write("5. If Facebook page found, use [company]_facebook.txt guide\n\n")
        out.write("IG and FB templates are in: " + ig_dir + "\n")
    
    log(f"Social DM guide created: {guide_path}")
    return True

def step_6_schedule_next(state):
    """Step 6: Schedule next pipeline run."""
    log("=" * 60)
    log("STEP 6: Schedule Next Run")
    log("=" * 60)
    
    next_run = datetime.now() + timedelta(hours=24)
    state["last_run"] = datetime.now().isoformat()
    state["next_run"] = next_run.isoformat()
    state["step_completed"] = 5
    save_state(state)
    
    log(f"Next Brevo batch available: {next_run.strftime('%Y-%m-%d %H:%M')}")
    log("Daily limit: 300 emails on Brevo free tier")
    log("Use --resume to continue from step 3 tomorrow")
    return True

def run_pipeline(args):
    state = load_state()
    start_step = args.step
    
    if args.resume:
        # Resume from last completed step
        last = state.get("step_completed", 0)
        start_step = min(last + 1, 3)  # Always restart at max step 3 for emails
        log(f"Resuming from step {start_step}")
    
    # Step 1: Server
    if start_step <= 1:
        if not step_1_start_server():
            log("Step 1 failed. Stopping.")
            return False
    
    # Step 2: Outreach generation
    if start_step <= 2:
        if not step_2_generate_outreach():
            log("Step 2 failed, but continuing...")
    
    # Step 3: Brevo email
    if start_step <= 3:
        result = step_3_brevo_email(args)
        if result == "limit_hit":
            log("Brevo limit hit. Moving to free alternatives.")
        elif result == "skipped":
            log("Brevo skipped (no API key). Moving to free alternatives.")
        elif result == "error":
            log("Brevo error. Moving to free alternatives.")
    
    # Step 4: WhatsApp (always runs as fallback)
    if start_step <= 4:
        step_4_whatsapp_free()
    
    # Step 5: Social media
    if start_step <= 5:
        step_5_social_media_dm()
    
    # Step 6: Schedule next
    step_6_schedule_next(state)
    
    log("=" * 60)
    log("PIPELINE COMPLETE")
    log("=" * 60)
    return True

def install_cron():
    """Install daily cron job."""
    script_path = os.path.abspath(__file__)
    cron_line = f"0 9 * * * cd {PROJECT_DIR} && /usr/bin/python3 {script_path} --resume &>> {PROJECT_DIR}/logs/cron.log 2>&1\n"
    
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', delete=False) as f:
        f.write(cron_line)
        temp = f.name
    
    run_cmd(f"(crontab -l 2>/dev/null; cat {temp}) | crontab -")
    os.unlink(temp)
    log("Cron installed: runs daily at 9 AM")
    log("View logs: tail -f ~/Documents/Claude/Projects/maid-lead-marketplace/logs/cron.log")

def main():
    parser = argparse.ArgumentParser(description="CleanMatch Cascade Pipeline")
    parser.add_argument("--run-now", action="store_true", help="Run full pipeline now")
    parser.add_argument("--dry-run", action="store_true", help="No emails actually sent")
    parser.add_argument("--resume", action="store_true", help="Resume from last state")
    parser.add_argument("--step", type=int, default=1, help="Start at specific step (1-6)")
    parser.add_argument("--install-cron", action="store_true", help="Install daily cron job")
    parser.add_argument("--delay", type=int, default=15, help="Seconds between emails")
    parser.add_argument("--email-limit", type=int, default=50, help="Max emails per run")
    args = parser.parse_args()
    
    os.makedirs(os.path.join(PROJECT_DIR, "logs"), exist_ok=True)
    
    if args.install_cron:
        install_cron()
        return
    
    if args.run_now or args.resume:
        run_pipeline(args)
    else:
        parser.print_help()
        print("\nTo run the pipeline: python3 cascade_pipeline.py --run-now")
        print("To resume from last run: python3 cascade_pipeline.py --resume")

if __name__ == "__main__":
    main()
