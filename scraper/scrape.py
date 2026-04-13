import requests
from bs4 import BeautifulSoup
import json
import time
import os
from slugify import slugify

BASE_URL = "https://sunnah.com/{collection}/{book}"

BOOKS = [
    {"name": "Sahih al-Bukhari", "slug": "bukhari", "total_books": 97},
    {"name": "Sahih Muslim", "slug": "muslim", "total_books": 56},
    {"name": "Jami at-Tirmidhi", "slug": "tirmidhi", "total_books": 49},
    {"name": "Sunan Abu Dawood", "slug": "abudawud", "total_books": 43},
    {"name": "Sunan an-Nasa'i", "slug": "nasai", "total_books": 52},
    {"name": "Sunan Ibn Majah", "slug": "ibnmajah", "total_books": 37}
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)"
}


def scrape_book(collection, book_number):
    url = BASE_URL.format(collection=collection, book=book_number)
    # print(f"Fetching: {url}")

    res = requests.get(url, headers=HEADERS)

    if res.status_code != 200:
        print(f"❌ Failed: {url}")
        return []

    soup = BeautifulSoup(res.text, "html.parser")

    # ✅ Book name
    book_name_tag = soup.select_one(".book_page_english_name")
    book_name = book_name_tag.get_text(strip=True) if book_name_tag else ""

    hadiths = []

    current_chapter_name = ""
    current_chapter_number = ""

    # Loop through chapters + hadiths in order
    for element in soup.select(".chapter, .actualHadithContainer"):

        # 📘 Capture chapter
        if "chapter" in element.get("class", []):
            chap_name = element.select_one(".englishchapter")
            chap_no = element.select_one(".echapno")

            current_chapter_name = chap_name.get_text(strip=True) if chap_name else ""
            current_chapter_number = (
                chap_no.get_text(strip=True).replace("(", "").replace(")", "")
                if chap_no else ""
            )

        # 📜 Capture hadith
        if "actualHadithContainer" in element.get("class", []):

            # English
            eng_container = element.select_one(".english_hadith_full")

            narrator = ""
            english = ""

            if eng_container:
                narrator_tag = eng_container.select_one(".hadith_narrated")
                text_tag = eng_container.select_one(".text_details")

                narrator = narrator_tag.get_text(" ", strip=True) if narrator_tag else ""
                english = text_tag.get_text(" ", strip=True) if text_tag else ""

            # Arabic
            arabic_tag = element.select_one(".arabic_text_details")
            arabic = arabic_tag.get_text(" ", strip=True) if arabic_tag else ""

            # Reference
            ref_tag = element.select_one(".hadith_reference_sticky")
            reference = ref_tag.get_text(strip=True) if ref_tag else ""

            # In-book reference
            inbook_tag = element.select_one(".hadith_reference td:nth-of-type(2)")
            inbook_reference = inbook_tag.get_text(strip=True) if inbook_tag else ""

            # Extract hadith number
            hadith_number = ""
            if reference:
                hadith_number = reference.split()[-1]

            if english or arabic:
                hadiths.append({
                    "arabic": arabic,
                    "english": english,
                    "urdu": "",
                    "narrator": narrator,
                    "collection": "Sahih al-Bukhari",
                    "book_number": book_number,
                    "book_name": book_name,
                    "chapter_number": current_chapter_number,
                    "chapter_name": current_chapter_name,
                    "hadith_number": hadith_number,
                    "reference": reference,
                    "inbook_reference": inbook_reference
                })

    # print(f"✔ Extracted: {len(hadiths)} hadiths\n")
    return hadiths


def run():
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    OUTPUT_DIR = os.path.join(BASE_DIR, "output", "raw")
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    for book in BOOKS:
        collection_name = book["name"]
        collection_slug = book["slug"]
        total_books = book["total_books"]

        print(f"\n📚 Starting: {collection_name}")

        file_path = os.path.join(OUTPUT_DIR, f"{collection_slug}.json")

        all_data = []
        hadith_id = 1

        for i in range(1, total_books + 1):
            book_data = scrape_book(collection_slug, i)

            for h in book_data:
                all_data.append({
                    "id": hadith_id,
                    "slug": slugify(h["english"][:50]) if h["english"] else f"hadith-{hadith_id}",
                    "arabic": h["arabic"],
                    "english": h["english"],
                    "urdu": "",
                    "narrator": h["narrator"],

                    "collection": collection_name,
                    "book_number": h["book_number"],
                    "book_name": h["book_name"],
                    "chapter_number": h["chapter_number"],
                    "chapter_name": h["chapter_name"],
                    "hadith_number": h["hadith_number"],
                    "reference": h["reference"],
                    "inbook_reference": h["inbook_reference"]
                })
                hadith_id += 1

            # Save progress
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(all_data, f, ensure_ascii=False, indent=2)

            # print(f"💾 {collection_slug}: Book {i} saved (Total: {len(all_data)})")

            time.sleep(1)

        # print(f"✅ Completed: {collection_name}")

if __name__ == "__main__":
    run()