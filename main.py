from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from typing import List, Optional
from pydantic import BaseModel
import os
from dotenv import load_dotenv
from scraper import run_apify_scraper
from database import engine, SessionLocal
import models
from sqlalchemy.orm import Session
import dns.resolver

load_dotenv(override=True)

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Lead Scraper Agent API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class ScrapeRequest(BaseModel):
    platform: str
    categories: List[str]
    location: str
    max_leads: Optional[int] = 10

def verify_lead_batch(db: Session, leads: List[models.Lead]):
    """Helper to verify DNS MX records for a batch of leads."""
    domain_cache = {}
    verified_count = 0
    
    for lead in leads:
        if not lead.email or '@' not in lead.email: continue
        
        domain = lead.email.split('@')[-1].lower()
        if domain in domain_cache:
            is_valid = domain_cache[domain]
        else:
            try:
                records = dns.resolver.resolve(domain, 'MX')
                is_valid = len(records) > 0
            except:
                is_valid = False
            domain_cache[domain] = is_valid
        
        lead.verification_status = "Verified" if is_valid else "Invalid Domain"
        if is_valid:
            lead.quality_score = "High"
            print(f"🔥 AUTO-VERIFIED GOLD: {lead.email}")
        verified_count += 1
    
    db.commit()
    return verified_count

@app.get("/")
def read_root():
    return {"message": "Lead Scraper API is Live with PostgreSQL"}

@app.get("/leads")
def get_saved_leads(db: Session = Depends(get_db)):
    leads = db.query(models.Lead).order_by(models.Lead.created_at.desc()).all()
    return {"status": "success", "data": leads}

@app.delete("/leads/clear")
def clear_all_leads(db: Session = Depends(get_db)):
    try:
        db.query(models.Lead).delete()
        db.commit()
        return {"status": "success", "message": "Database cleared"}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/leads/verify-all")
async def verify_all_emails(db: Session = Depends(get_db)):
    try:
        leads = db.query(models.Lead).filter(models.Lead.verification_status == "Unverified").all()
        if not leads:
            return {"status": "success", "verified": 0, "message": "All current leads are already checked."}
        
        count = verify_lead_batch(db, leads)
        return {"status": "success", "verified": count}
    except Exception as e:
        return {"status": "error", "message": str(e)}

from fastapi import FastAPI, HTTPException, Depends, BackgroundTasks

# ... rest of imports

def perform_scrape_and_save(request: ScrapeRequest):
    """Background worker to ensure data is saved even if client disconnects."""
    try:
        print(f"🚀 BACKGROUND MISSION START: {request.categories} in {request.location}")
        results = run_apify_scraper(
            platform=request.platform,
            categories=request.categories,
            location=request.location,
            max_leads=request.max_leads
        )
        
        if not results:
            print("⚠️ Background Mission: No results found.")
            return

        db = SessionLocal()
        try:
            existing_place_ids = {row[0] for row in db.query(models.Lead.place_id).all()}
            new_leads_to_add = []
            
            for item in results:
                p_id = str(item['place_id'])
                if p_id not in existing_place_ids:
                    new_lead = models.Lead(
                        name=item['name'],
                        phone=item['phone'],
                        website=item['website'],
                        address=item['address'],
                        email=item['email'],
                        category=item['category'],
                        rating=item['rating'],
                        place_id=p_id,
                        verification_status="Unverified",
                        quality_score="Medium"
                    )
                    new_leads_to_add.append(new_lead)
                    existing_place_ids.add(p_id)

            if new_leads_to_add:
                db.add_all(new_leads_to_add)
                db.commit()
                print(f"⚡ Launching Automatic DNS Check for {len(new_leads_to_add)} leads...")
                verify_lead_batch(db, new_leads_to_add)
                print(f"✅ MISSION ACCOMPLISHED: {len(new_leads_to_add)} leads secured in Neon.")
        finally:
            db.close()
    except Exception as e:
        print(f"❌ BACKGROUND CRITICAL ERROR: {str(e)}")

@app.post("/scrape")
async def scrape_leads(request: ScrapeRequest, background_tasks: BackgroundTasks):
    # Initiate the long-running task in the background
    background_tasks.add_task(perform_scrape_and_save, request)
    return {
        "status": "success", 
        "message": "Intelligence scan initiated in background. Results will appear in dashboard shortly.",
        "leads_found": "Pending" 
    }

class StatusUpdateRequest(BaseModel):
    status: str

@app.patch("/leads/{lead_id}/status")
async def update_lead_status(lead_id: int, request: StatusUpdateRequest, db: Session = Depends(get_db)):
    lead = db.query(models.Lead).filter(models.Lead.id == lead_id).first()
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    
    lead.pipeline_status = request.status
    db.commit()
    return {"status": "success", "message": f"Lead marked as {request.status}"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
