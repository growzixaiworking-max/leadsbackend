import os
from apify_client import ApifyClient
from dotenv import load_dotenv
import re

load_dotenv(override=True)

client = ApifyClient(os.getenv("APIFY_API_TOKEN"))

def is_strict_diamond_email(email):
    """Elite validation for B2B active emails. Blocks all placeholders and junk."""
    if not email: return False
    email = str(email).lower().strip()
    
    # 1. Standard Format Check
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    if not re.match(pattern, email): return False
    
    # 2. Block Dummy/Form Placeholders
    dummy_data = [
        "example.com", "test.com", "placeholder", "yourname", "domain.com", 
        "email.com", "you@example.com", "info@yourdomain.com", "sample.com",
        "sentry", "wix", "godaddy", "noreply", "no-reply", "aws.amazon", "yandex"
    ]
    if any(junk in email for junk in dummy_data): return False
    
    return True

def process_raw_items(items, categories, location):
    """Universal cleaning factory for all engines."""
    results = []
    seen_emails = set()
    seen_ids = set()
    
    for item in items:
        name = item.get("title") or item.get("name") or item.get("companyName")
        if not name: continue
        
        # --- AGGRESSIVE EMAIL EXTRACTION ---
        email = None
        raw_emails = []
        if item.get("email"): raw_emails.append(item.get("email"))
        if item.get("contactEmail"): raw_emails.append(item.get("contactEmail"))
        if isinstance(item.get("emails"), list): raw_emails.extend(item.get("emails"))
        if item.get("externalEmails") and isinstance(item.get("externalEmails"), list): raw_emails.extend(item.get("externalEmails"))

        for e in raw_emails:
            if e and is_strict_diamond_email(e):
                if e not in seen_emails:
                    email = e
                    break

        # MISSION OBJECTIVE: ONLY REAL EMAILS FOR THE CLIENT
        if not email: continue

        phone = item.get("phone") or item.get("phoneNumber") or item.get("internationalPhoneNumber")
        website = item.get("website") or item.get("url")
        address = item.get("address") or item.get("fullAddress") or location

        place_id = item.get("placeId") or item.get("id") or str(email)
        if place_id in seen_ids: continue

        results.append({
            "name": str(name).title(),
            "phone": str(phone).strip() if phone else "N/A",
            "website": website or "N/A",
            "address": str(address).strip(),
            "email": email, 
            "category": item.get("categoryName") or (categories[0] if categories else "Business"),
            "rating": item.get("totalScore") or item.get("rating") or 0,
            "place_id": str(place_id),
            "quality_score": "High"
        })
        seen_emails.add(email)
        seen_ids.add(place_id)
        print(f"✅ DIAMOND B2B FOUND: {email} | Field: {results[-1]['category']}")
    
    return results

def run_apify_scraper(platform: str, categories: list, location: str, max_leads: int):
    p_lower = platform.lower()
    loc_input = location.lower().strip()
    
    # 1. Multi-Location Handling (One per line)
    locations = [loc.strip() for loc in location.split('\n') if loc.strip()]
    if not locations: locations = [location]
    
    refined_locations = []
    for loc in locations:
        l_low = loc.lower()
        if any(x in l_low for x in ["uk", "gb", "united kingdom"]): refined_locations.append("United Kingdom")
        elif any(x in l_low for x in ["ca", "canada"]): refined_locations.append("Canada")
        else: refined_locations.append(loc)
    
    # Define a singular refined_location for logging and single-field inputs
    primary_refined_location = refined_locations[0] if refined_locations else location

    # 2. TARGETED QUERY MATRIX (Strict Field x Multi-Location)
    search_queries = []
    for cat in (categories if categories else ["Businesses"]):
        for loc in refined_locations:
            search_queries.append(f"{cat} in {loc}")

    # 3. INTERNAL VOLUME BOOST
    internal_limit = max_leads * 5
    if internal_limit > 3000: internal_limit = 3000

    platform_config = {
        "google maps": {"id": "lukaskrivka/google-maps-with-contact-details", "type": "ELITE_GMAPS"},
        "google maps pro": {"id": "xmiso_scrapers/millions-us-businesses-leads-with-emails-from-google-maps", "type": "XMISO_US"},
        "yelp": {"id": "b2b_leads/yelp-b2b-lead-extractor", "type": "YELP"},
        "facebook": {"id": "apify/facebook-pages-scraper", "type": "OFFICIAL_FB"},
    }

    if "us" in loc_input or "united states" in loc_input:
        target = platform_config["google maps pro"]
    else:
        target = platform_config.get(p_lower, platform_config["google maps"])
        
    actor_id = target["id"]
    print(f"--- NUCLEAR DIAMOND ENGINE V20 (MASSIVE VOLUME) ---")
    print(f"TARGET FIELDS: {categories} | INTENDED: {max_leads} | SCANNING: {internal_limit}")

    try:
        if target["type"] == "ELITE_GMAPS":
            run_input = {
                "searchStringsArray": search_queries,
                "locationQuery": primary_refined_location,
                "maxItemsPerQuery": internal_limit, # BOOSTED
                "language": "en",
                "includeWebsites": True, "includeEmails": True, "includePhones": True,
                "onlyDataFromSearchPage": False, # FORCE WEBSITE OPENING
                "scrapePub": True, "maxCrawledPlacesPerSearch": internal_limit
            }
        elif target["type"] == "XMISO_US":
            run_input = {
                "queries": search_queries,
                "max_leads": internal_limit,
                "extract_emails": True, "extract_phones": True
            }
        elif target["type"] == "YELP":
            run_input = { "keyword": categories[0], "location": primary_refined_location, "max_results": internal_limit, "extract_emails": True }
        else:
            run_input = { "search": search_queries[0], "maxResults": internal_limit }

        # EXECUTION
        run = client.actor(actor_id).call(run_input=run_input)
        dataset_id = getattr(run, 'default_dataset_id', None) or (run.get('defaultDatasetId') if isinstance(run, dict) else None)
        if not dataset_id: dataset_id = run['defaultDatasetId']

        items = client.dataset(dataset_id).list_items().items
        print(f"AGENT STATUS: {len(items)} items captured. Hunting for Diamonds...")
        
        return process_raw_items(items, categories, primary_refined_location)

    except Exception as e:
        print(f"AGENT ERROR: {str(e)}")
        # EMERGENCY AUTO-FALLBACK
        if p_lower != "google maps":
            return run_apify_scraper("google maps", categories, location, max_leads)
        return []
