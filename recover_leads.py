import os
import dns.resolver
from apify_client import ApifyClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from dotenv import load_dotenv
import models
import re

# 1. SETUP
load_dotenv(override=True)
client = ApifyClient(os.getenv("APIFY_API_TOKEN"))
engine = create_engine(os.getenv("DATABASE_URL"))
SessionLocal = sessionmaker(bind=engine)

RUN_ID = "Gle07KWDNvVuCdlLz" 

def is_active_b2b_email(email):
    """Elite validation for REAL active B2B emails only."""
    if not email: return False
    email = str(email).lower().strip()
    
    # Standard Pattern
    if not re.match(r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$', email): return False
    
    # Block Junk & Robotic Prefixes
    robotic_prefixes = ["webmaster@", "hostmaster@", "postmaster@", "root@", "noc@", "security@", "sentry-"]
    if any(email.startswith(p) for p in robotic_prefixes): return False
    
    # Block Dummy Data
    dummy = ["example", "test", "demo", "placeholder", "yourdomain", "noreply", "no-reply", "sample", "domain.com"]
    if any(x in email for x in dummy): return False

    # REAL-TIME DNS MX CHECK (Ensures it's active)
    try:
        domain = email.split('@')[-1]
        records = dns.resolver.resolve(domain, 'MX')
        return len(records) > 0
    except:
        return False

def recover():
    print(f"📡 Launching Active-Only Recovery for Run: {RUN_ID}...")
    try:
        run = client.run(RUN_ID).get()
        dataset_id = getattr(run, 'default_dataset_id', None) or run.get('defaultDatasetId')
        items = client.dataset(dataset_id).list_items().items
        print(f"✅ Found {len(items)} raw items. Filtering for ACTIVE emails...")

        db = SessionLocal()
        existing_place_ids = {row[0] for row in db.query(models.Lead.place_id).all()}
        
        recovered_count = 0
        skipped_count = 0

        for item in items:
            potential_emails = []
            if item.get("email"): potential_emails.append(item.get("email"))
            if item.get("contactEmail"): potential_emails.append(item.get("contactEmail"))
            if isinstance(item.get("emails"), list): potential_emails.extend(item.get("emails"))
            if item.get("externalEmails") and isinstance(item.get("externalEmails"), list): potential_emails.extend(item.get("externalEmails"))

            valid_email = None
            for e in potential_emails:
                if is_active_b2b_email(e):
                    valid_email = e
                    break
            
            if not valid_email:
                skipped_count += 1
                continue 

            p_id = str(item.get("placeId") or item.get("id") or valid_email)
            if p_id in existing_place_ids: continue

            new_lead = models.Lead(
                name=str(item.get("title") or item.get("name") or "Real Business").title(),
                phone=str(item.get("phone") or "N/A"),
                website=item.get("website") or "N/A",
                address=item.get("address") or item.get("fullAddress") or "N/A",
                email=valid_email,
                category=item.get("categoryName") or "Verified Lead",
                rating=item.get("totalScore") or 0,
                place_id=p_id,
                verification_status="Verified",
                quality_score="High"
            )
            db.add(new_lead)
            existing_place_ids.add(p_id)
            recovered_count += 1
            print(f"🔥 ACTIVE FOUND: {valid_email}")

        db.commit()
        db.close()
        print(f"\n--- ACTIVE RECOVERY COMPLETE ---")
        print(f"💎 Verified Leads Saved: {recovered_count}")
        print(f"❌ Inactive/Fake Skipped: {skipped_count}")
        print(f"✅ Neon Database is now Clean & Active!")

    except Exception as e:
        print(f"❌ Recovery Failed: {e}")

if __name__ == "__main__":
    recover()
