"""
Urdu Translation Scraper for Hadith CDN
========================================
Fetches Urdu translations from sunnah.com's AJAX endpoint
and merges them into the existing raw hadith JSON files.

sunnah.com loads Urdu text lazily via:
    GET /ajax/urdu/{collection_slug}/{book_number}

Each response is a JSON array of objects:
    {
        "matchingArabicURN": "<number>",   # matches the URN of the Arabic/English hadith
        "hadithSanad": "<urdu narrator chain>",
        "hadithText": "<urdu hadith text>"
    }

Usage:
    python scraper/scrape_urdu.py                    # Process all collections
    python scraper/scrape_urdu.py --collection bukhari  # Process one collection
    python scraper/scrape_urdu.py --dry-run           # Preview without saving
"""

import requests
from bs4 import BeautifulSoup
import json
import time
import os
import re
import argparse

AJAX_URL = "https://sunnah.com/ajax/urdu/{collection}/{book}"
BOOK_PAGE_URL = "https://sunnah.com/{collection}/{book}"

BOOKS = [
    {"name": "Sahih al-Bukhari", "slug": "bukhari", "total_books": 97},
    {"name": "Sahih Muslim", "slug": "muslim", "total_books": 56},
    {"name": "Jami at-Tirmidhi", "slug": "tirmidhi", "total_books": 49},
    {"name": "Sunan Abu Dawood", "slug": "abudawud", "total_books": 43},
    {"name": "Sunan an-Nasa'i", "slug": "nasai", "total_books": 52},
    {"name": "Sunan Ibn Majah", "slug": "ibnmajah", "total_books": 37},
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36",
    "X-Requested-With": "XMLHttpRequest",
    "Accept": "application/json, text/javascript, */*; q=0.01",
}


def strip_html(text):
    """Remove HTML tags from text while preserving content."""
    if not text:
        return ""
    # Use BeautifulSoup for safe HTML stripping
    soup = BeautifulSoup(text, "html.parser")
    return soup.get_text(" ", strip=True)


def clean_urdu_text(sanad, text):
    """Combine sanad and text into a clean Urdu string."""
    sanad = strip_html(sanad).strip() if sanad else ""
    text = strip_html(text).strip() if text else ""

    if sanad and text:
        return f"{sanad} {text}"
    return text or sanad


def fetch_urdu_for_book(collection_slug, book_number, retries=3):
    """
    Fetch Urdu translations for a specific book via the AJAX endpoint.
    Returns a list of dicts with matchingArabicURN, hadithSanad, hadithText.
    """
    url = AJAX_URL.format(collection=collection_slug, book=book_number)

    for attempt in range(retries):
        try:
            # Set referer to mimic browser behavior
            headers = {
                **HEADERS,
                "Referer": BOOK_PAGE_URL.format(
                    collection=collection_slug, book=book_number
                ),
            }
            res = requests.get(url, headers=headers, timeout=30)

            if res.status_code == 200:
                data = res.json()
                if isinstance(data, list):
                    return data
                return []
            elif res.status_code == 404:
                # No Urdu translation available for this book
                return []
            else:
                print(f"    ⚠ HTTP {res.status_code} for book {book_number} "
                      f"(attempt {attempt + 1}/{retries})")

        except requests.exceptions.JSONDecodeError:
            print(f"    ⚠ Invalid JSON for book {book_number}")
            return []
        except requests.exceptions.RequestException as e:
            print(f"    ⚠ Request error: {e} (attempt {attempt + 1}/{retries})")

        time.sleep(2 * (attempt + 1))  # Exponential backoff

    return []


def build_hadith_lookup(hadiths):
    """
    Build multiple lookup dictionaries for matching Urdu to existing hadiths.
    We try multiple strategies since the matchingArabicURN format may vary.
    """
    # Strategy 1: Match by hadith_number (e.g., "1", "2", ...)
    by_hadith_number = {}
    for i, h in enumerate(hadiths):
        hnum = str(h.get("hadith_number", "")).strip()
        if hnum:
            by_hadith_number[hnum] = i

    # Strategy 2: Match by reference suffix number (e.g., "Sahih al-Bukhari 1" -> "1")
    by_ref_number = {}
    for i, h in enumerate(hadiths):
        ref = h.get("reference", "")
        if ref:
            parts = ref.split()
            if parts:
                by_ref_number[parts[-1]] = i

    return by_hadith_number, by_ref_number


def merge_urdu_into_collection(collection_slug, dry_run=False):
    """Load existing raw JSON, fetch Urdu for each book, and merge."""
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    raw_file = os.path.join(BASE_DIR, "output", "raw", f"{collection_slug}.json")

    if not os.path.exists(raw_file):
        print(f"  ❌ Raw file not found: {raw_file}")
        return

    with open(raw_file, "r", encoding="utf-8") as f:
        hadiths = json.load(f)

    by_hadith_number, by_ref_number = build_hadith_lookup(hadiths)

    book_config = next((b for b in BOOKS if b["slug"] == collection_slug), None)
    if not book_config:
        print(f"  ❌ Unknown collection: {collection_slug}")
        return

    total_matched = 0
    total_urdu = 0
    total_already = 0

    for book_num in range(1, book_config["total_books"] + 1):
        print(f"  📖 Book {book_num}/{book_config['total_books']}...", end=" ", flush=True)

        urdu_data = fetch_urdu_for_book(collection_slug, book_num)

        if not urdu_data:
            print("(no Urdu data)")
            time.sleep(1)
            continue

        matched = 0

        for item in urdu_data:
            urn = str(item.get("matchingArabicURN", "")).strip()
            urdu_text = clean_urdu_text(
                item.get("hadithSanad", ""),
                item.get("hadithText", ""),
            )

            if not urdu_text:
                continue

            total_urdu += 1

            # Try matching by hadith_number first, then by reference number
            idx = by_hadith_number.get(urn) or by_ref_number.get(urn)

            if idx is not None:
                if hadiths[idx].get("urdu", ""):
                    total_already += 1
                hadiths[idx]["urdu"] = urdu_text
                matched += 1
            # If no match found, it may be a URN not directly in our data

        total_matched += matched
        print(f"✅ {matched}/{len(urdu_data)} matched")
        time.sleep(1.5)  # Be respectful to the server

    if not dry_run:
        with open(raw_file, "w", encoding="utf-8") as f:
            json.dump(hadiths, f, ensure_ascii=False, indent=2)
        print(f"\n  💾 Saved to: {raw_file}")
    else:
        print(f"\n  🔍 DRY RUN — no files written")

    # Count how many hadiths now have Urdu
    urdu_count = sum(1 for h in hadiths if h.get("urdu", ""))
    print(f"  📊 Summary for {collection_slug}:")
    print(f"     Total hadiths: {len(hadiths)}")
    print(f"     Urdu matched this run: {total_matched}")
    print(f"     Already had Urdu: {total_already}")
    print(f"     Now have Urdu: {urdu_count}/{len(hadiths)} "
          f"({urdu_count * 100 // len(hadiths)}%)")


def run(collection=None, dry_run=False):
    if collection:
        targets = [b for b in BOOKS if b["slug"] == collection]
        if not targets:
            print(f"❌ Unknown collection: {collection}")
            print(f"   Available: {', '.join(b['slug'] for b in BOOKS)}")
            return
    else:
        targets = BOOKS

    for book in targets:
        print(f"\n📚 Processing: {book['name']} ({book['slug']})")
        print(f"   Books to scan: {book['total_books']}")
        merge_urdu_into_collection(book["slug"], dry_run=dry_run)

    print("\n" + "=" * 50)
    print("🎉 Done! Now run the processors to update CDN files:")
    print("   python processor/clean.py")
    print("   python processor/split.py")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch Urdu translations from sunnah.com")
    parser.add_argument(
        "--collection", "-c",
        help="Process a specific collection (e.g., bukhari, muslim)",
        default=None,
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview without saving changes",
    )
    args = parser.parse_args()
    run(collection=args.collection, dry_run=args.dry_run)