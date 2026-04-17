"""
Hadith Urdu Translator — FREE (Google Translate)
==================================================
Translates hadith English text to Urdu using Google Translate.
Completely free, no API key needed.

Uses the `googletrans` library which wraps Google Translate's Ajax API.
Translates from English to Urdu (Google Translate handles English→Urdu well).
Arabic text is preserved as-is since it's the original.

Features:
    - 100% FREE — no API key, no account needed
    - Auto-resume: skips hadiths that already have Urdu translation
    - Saves progress after every N hadiths (safe to Ctrl+C and restart)
    - Smart rate limiting to avoid getting blocked
    - Combines narrator + hadith text for full context translation

Prerequisites:
    pip install googletrans==4.0.2

Usage:
    python scraper/translate_urdu.py                                # all collections
    python scraper/translate_urdu.py -c bukhari                     # one collection
    python scraper/translate_urdu.py -c bukhari --limit 20          # test with 20
    python scraper/translate_urdu.py -c bukhari --limit 5 --dry-run # preview only
    python scraper/translate_urdu.py --save-every 50                # save every 50

Tips:
    - If you get rate limited (429 errors), increase --delay (default: 1.5s)
    - You can safely stop and restart — it picks up where it left off
    - Run one collection at a time for best results
    - For 33,700 hadiths at 1.5s delay ≈ ~14 hours total
"""

import json
import os
import sys
import time
import asyncio
import argparse

try:
    from googletrans import Translator
except ImportError:
    print("❌ Please install googletrans:")
    print("   pip install googletrans==4.0.2")
    sys.exit(1)

# ─── Config ───────────────────────────────────────────────────────────

COLLECTIONS = [
    {"name": "Sahih al-Bukhari",   "slug": "bukhari"},
    {"name": "Sahih Muslim",       "slug": "muslim"},
    {"name": "Jami at-Tirmidhi",   "slug": "tirmidhi"},
    {"name": "Sunan Abu Dawood",   "slug": "abudawud"},
    {"name": "Sunan an-Nasa'i",    "slug": "nasai"},
    {"name": "Sunan Ibn Majah",    "slug": "ibnmajah"},
]

DEFAULT_DELAY = 0.5        # seconds between requests per worker
DEFAULT_SAVE_EVERY = 50    # save to disk every N translations
DEFAULT_WORKERS = 5        # concurrent translation workers
MAX_RETRIES = 3


# ─── Translation ──────────────────────────────────────────────────────

async def translate_single(translator, text, retries=MAX_RETRIES, delay=DEFAULT_DELAY):
    """Translate a single English text to Urdu with retry logic."""
    for attempt in range(1, retries + 1):
        try:
            result = await translator.translate(text, src='en', dest='ur')
            return result.text
        except Exception as e:
            error_str = str(e)
            if "429" in error_str or "Too Many" in error_str:
                wait = delay * (2 ** attempt)  # exponential backoff
                print(f"\n    ⏳ Rate limited, waiting {wait:.0f}s "
                      f"(attempt {attempt}/{retries})")
                await asyncio.sleep(wait)
            elif "5xx" in error_str or "500" in error_str:
                wait = 5 * attempt
                print(f"\n    ⚠ Server error, retrying in {wait}s "
                      f"(attempt {attempt}/{retries})")
                await asyncio.sleep(wait)
            else:
                print(f"\n    ❌ Error: {e} (attempt {attempt}/{retries})")
                await asyncio.sleep(delay * attempt)

    return ""


def build_translation_text(hadith):
    """
    Build the English text to translate.
    Combines narrator + hadith text for full context.
    Normalizes whitespace so Google Translate gets clean input.
    """
    narrator = hadith.get("narrator", "").strip()
    english = hadith.get("english", "").strip()

    if not english:
        return ""

    # IMPORTANT: Normalize all whitespace/newlines into single spaces
    # Google Translate treats \n as sentence breaks, causing fragmented output
    english = " ".join(english.split())

    # If narrator is provided separately, prepend it
    if narrator:
        # Remove "Narrated" prefix if already present in narrator field
        clean_narrator = narrator
        if clean_narrator.lower().startswith("narrated"):
            clean_narrator = clean_narrator[len("narrated"):].strip().lstrip(":")
            clean_narrator = clean_narrator.strip()
        return f"Narrated {clean_narrator}: {english}"

    return english


# ─── Main Processing ──────────────────────────────────────────────────

async def translate_worker(translator, task_queue, results, delay, semaphore):
    """Worker that pulls hadiths from queue and translates them."""
    while True:
        try:
            item = task_queue.get_nowait()
        except asyncio.QueueEmpty:
            break

        idx, batch_idx, total, hadith = item
        ref = hadith.get("reference", f"#{idx}")

        text = build_translation_text(hadith)
        if not text:
            results[idx] = ""
            continue

        async with semaphore:
            urdu = await translate_single(translator, text, delay=delay)
            results[idx] = urdu

            progress = f"[{batch_idx}/{total}]"
            if urdu:
                preview = urdu[:50] + "..." if len(urdu) > 50 else urdu
                print(f"  {progress} {ref} ✅ {preview}")
            else:
                print(f"  {progress} {ref} ❌ failed")

            await asyncio.sleep(delay)


async def process_collection(slug, limit=None, delay=DEFAULT_DELAY,
                              save_every=DEFAULT_SAVE_EVERY, dry_run=False,
                              workers=DEFAULT_WORKERS):
    """Translate all untranslated hadiths in a collection using concurrent workers."""
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    raw_file = os.path.join(BASE_DIR, "output", "raw", f"{slug}.json")

    if not os.path.exists(raw_file):
        print(f"  ❌ File not found: {raw_file}")
        return

    with open(raw_file, "r", encoding="utf-8") as f:
        hadiths = json.load(f)

    # Find hadiths that need translation
    needs_translation = []
    for i, h in enumerate(hadiths):
        if not h.get("urdu", "").strip():
            if h.get("english", "").strip():
                needs_translation.append(i)

    already_done = len(hadiths) - len(needs_translation)
    total_to_do = min(len(needs_translation), limit) if limit else len(needs_translation)

    print(f"  Total hadiths:     {len(hadiths)}")
    print(f"  Already have Urdu: {already_done}")
    print(f"  Need translation:  {len(needs_translation)}")
    print(f"  Will translate:    {total_to_do}")
    print(f"  Workers:           {workers} concurrent")

    if total_to_do > 0:
        est_minutes = (total_to_do * delay) / (60 * workers)
        print(f"  Estimated time:    ~{est_minutes:.0f} minutes")

    print()

    if total_to_do == 0:
        print("  ✅ Nothing to translate!")
        return

    if dry_run:
        for batch_idx in range(total_to_do):
            idx = needs_translation[batch_idx]
            h = hadiths[idx]
            ref = h.get("reference", f"#{idx}")
            text = build_translation_text(h)
            print(f"  [{batch_idx+1}/{total_to_do}] {ref} (dry run) {(text or '')[:60]}...")
        return

    # Process in chunks for periodic saving
    translated_count = 0
    failed_count = 0

    for chunk_start in range(0, total_to_do, save_every):
        chunk_end = min(chunk_start + save_every, total_to_do)
        chunk_indices = needs_translation[chunk_start:chunk_end]

        # Build task queue
        task_queue = asyncio.Queue()
        results = {}

        for i, idx in enumerate(chunk_indices):
            task_queue.put_nowait((idx, chunk_start + i + 1, total_to_do, hadiths[idx]))

        # Semaphore limits concurrent requests
        semaphore = asyncio.Semaphore(workers)

        # Launch workers
        async with Translator() as translator:
            worker_tasks = []
            for _ in range(min(workers, len(chunk_indices))):
                task = asyncio.create_task(
                    translate_worker(translator, task_queue, results, delay, semaphore)
                )
                worker_tasks.append(task)

            await asyncio.gather(*worker_tasks)

        # Merge results back
        chunk_translated = 0
        chunk_failed = 0
        for idx, urdu in results.items():
            if urdu:
                hadiths[idx]["urdu"] = urdu
                chunk_translated += 1
            else:
                chunk_failed += 1

        translated_count += chunk_translated
        failed_count += chunk_failed

        # Save progress
        with open(raw_file, "w", encoding="utf-8") as f:
            json.dump(hadiths, f, ensure_ascii=False, indent=2)
        print(f"  💾 Saved — {translated_count} translated, "
              f"{total_to_do - chunk_end} remaining")

    # Stats
    urdu_count = sum(1 for h in hadiths if h.get("urdu", "").strip())
    print(f"\n  📊 Results for {slug}:")
    print(f"     Translated this run: {translated_count}")
    if failed_count:
        print(f"     Failed: {failed_count}")
    print(f"     Total with Urdu now: {urdu_count}/{len(hadiths)} "
          f"({urdu_count * 100 // max(len(hadiths), 1)}%)")


def main():
    parser = argparse.ArgumentParser(
        description="Translate hadith to Urdu using Google Translate (FREE)"
    )
    parser.add_argument(
        "-c", "--collection",
        help="Process a specific collection (e.g., bukhari, muslim)",
        default=None,
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Max hadiths to translate (for testing)",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=DEFAULT_DELAY,
        help=f"Seconds between requests (default: {DEFAULT_DELAY})",
    )
    parser.add_argument(
        "--save-every",
        type=int,
        default=DEFAULT_SAVE_EVERY,
        help=f"Save progress every N translations (default: {DEFAULT_SAVE_EVERY})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview without translating or saving",
    )
    parser.add_argument(
        "-w", "--workers",
        type=int,
        default=DEFAULT_WORKERS,
        help=f"Concurrent translation workers (default: {DEFAULT_WORKERS})",
    )
    args = parser.parse_args()

    # Select collections
    if args.collection:
        targets = [c for c in COLLECTIONS if c["slug"] == args.collection]
        if not targets:
            print(f"❌ Unknown collection: {args.collection}")
            print(f"   Available: {', '.join(c['slug'] for c in COLLECTIONS)}")
            sys.exit(1)
    else:
        targets = COLLECTIONS

    print("=" * 55)
    print("  Hadith Urdu Translator — Google Translate (FREE)")
    print("=" * 55)
    print(f"  Workers:     {args.workers} concurrent")
    print(f"  Delay:       {args.delay}s per worker")
    print(f"  Save every:  {args.save_every} translations")
    print(f"  Limit:       {args.limit or 'none'}")
    print(f"  Dry run:     {args.dry_run}")
    print(f"  Collections: {', '.join(c['slug'] for c in targets)}")
    print("=" * 55)

    for col in targets:
        print(f"\n📚 {col['name']} ({col['slug']})")
        print("-" * 40)
        asyncio.run(process_collection(
            slug=col["slug"],
            limit=args.limit,
            delay=args.delay,
            save_every=args.save_every,
            dry_run=args.dry_run,
            workers=args.workers,
        ))

    print("\n" + "=" * 55)
    print("🎉 Done!")
    print()
    print("Next steps:")
    print("  python processor/clean.py    # clean & normalize")
    print("  python processor/split.py    # split into CDN chunks")
    print("  git add -A && git commit -m 'feat: add Urdu translations'")
    print("=" * 55)


if __name__ == "__main__":
    main()
