import json
import os
from slugify import slugify


def clean_text(text):
    return " ".join(text.split()) if text else ""


def clean_narrator(narrator):
    if not narrator:
        return ""
    return narrator.replace("Narrated", "").strip(": ").strip()


def process_file(input_file, output_file):
    print(f"\n🧹 Cleaning: {input_file}")

    with open(input_file, encoding="utf-8") as f:
        data = json.load(f)

    cleaned = []

    for i, h in enumerate(data, start=1):
        english = clean_text(h.get("english", ""))
        arabic = clean_text(h.get("arabic", ""))
        narrator = clean_narrator(h.get("narrator", ""))

        cleaned.append({
            "id": i,
            "slug": slugify(english[:50]) if english else f"hadith-{i}",
            "arabic": arabic,
            "english": english,
            "urdu": h.get("urdu", ""),
            "narrator": narrator,

            # ✅ Preserve metadata if available
            "collection": h.get("collection", ""),
            "book_number": h.get("book_number", ""),
            "book_name": h.get("book_name", ""),
            "chapter_number": h.get("chapter_number", ""),
            "chapter_name": h.get("chapter_name", ""),
            "hadith_number": h.get("hadith_number", str(i)),
            "reference": h.get("reference", ""),
            "inbook_reference": h.get("inbook_reference", "")
        })

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(cleaned, f, ensure_ascii=False, indent=2)

    print(f"✅ Saved cleaned file: {output_file}")
    print(f"📊 Total records: {len(cleaned)}")


def run_all():
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    INPUT_DIR = os.path.join(BASE_DIR, "output", "raw")
    OUTPUT_DIR = os.path.join(BASE_DIR, "output", "clean")

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    for file in os.listdir(INPUT_DIR):
        if file.endswith(".json"):
            input_path = os.path.join(INPUT_DIR, file)
            output_path = os.path.join(OUTPUT_DIR, file.replace(".json", "_clean.json"))

            process_file(input_path, output_path)


if __name__ == "__main__":
    run_all()