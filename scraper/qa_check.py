"""
Hadith Urdu Translation QA — Fast, Free, Offline
==================================================
Validates all Urdu translations using smart heuristic checks.
No API key needed. Processes 33,700 hadiths in seconds.

Checks performed:
  1. MISSING      — Hadith has English but no Urdu
  2. TOO_SHORT    — Urdu is suspiciously short compared to English
  3. TOO_LONG     — Urdu is suspiciously long (possible Arabic leak)
  4. ARABIC_LEAK  — Urdu contains Arabic isnad patterns (حَدَّثَنَا، أَخْبَرَنَا)
  5. ENGLISH_LEAK — Urdu still contains English words
  6. GARBLED      — Urdu has broken encoding or junk characters
  7. WRONG_TERM   — Known bad translations (آرام کرنا for "relieve himself" etc.)
  8. NO_HONORIFIC — Missing صلی اللہ علیہ وسلم when Prophet is mentioned
  9. DUPLICATE    — Same Urdu text used for different hadiths
  10. NEWLINE_BREAK — Translation has broken newlines mid-sentence

Usage:
    python scraper/qa_check.py                        # check all
    python scraper/qa_check.py -c bukhari             # one collection
    python scraper/qa_check.py --fix-auto             # auto-fix what we can
    python scraper/qa_check.py --report               # save report to file
    python scraper/qa_check.py --severity fail        # show only failures
"""

import json
import os
import sys
import re
import argparse
from collections import Counter, defaultdict

# ─── Config ───────────────────────────────────────────────────────────

COLLECTIONS = [
    {"name": "Sahih al-Bukhari",   "slug": "bukhari"},
    {"name": "Sahih Muslim",       "slug": "muslim"},
    {"name": "Jami at-Tirmidhi",   "slug": "tirmidhi"},
    {"name": "Sunan Abu Dawood",   "slug": "abudawud"},
    {"name": "Sunan an-Nasa'i",    "slug": "nasai"},
    {"name": "Sunan Ibn Majah",    "slug": "ibnmajah"},
]

# Arabic isnad markers — these should NOT appear in Urdu translation
ARABIC_ISNAD_PATTERNS = [
    "حَدَّثَنَا", "أَخْبَرَنَا", "عَنْ", "قَالَ",
    "حدثنا", "أخبرنا",
    "رضي الله عنه",   # This is Arabic form; Urdu uses رضی اللہ عنہ
    "صلى الله عليه وسلم",  # Arabic form; Urdu uses صلی اللہ علیہ وسلم
]

# English words that should NOT appear in Urdu
ENGLISH_LEAK_WORDS = [
    "narrated", "reported", "chapter", "book", "volume",
    "the prophet", "allah's messenger", "said", "that",
    "was", "were", "have", "has", "had", "which", "when",
    "from", "about", "with", "this", "they", "them",
]

# Known bad Google Translate patterns
WRONG_TERM_PATTERNS = [
    {
        "english_trigger": "relieve himself",
        "bad_urdu": ["آرام کرنے", "آرام کرنا", "راحت"],
        "correct": "قضائے حاجت",
        "issue": "WRONG_TERM: 'relieve himself' → should be 'قضائے حاجت' not 'آرام کرنا'",
    },
    {
        "english_trigger": "ablution",
        "bad_urdu": ["غسل خانہ"],
        "correct": "وضو",
        "issue": "WRONG_TERM: 'ablution' → should be 'وضو'",
    },
    {
        "english_trigger": "prayer",
        "bad_urdu": ["دعا"],  # prayer as salah ≠ dua
        "correct": "نماز",
        "issue": "WRONG_TERM: 'prayer' (salah) may be mistranslated as 'دعا' instead of 'نماز'",
    },
    {
        "english_trigger": "fast",
        "bad_urdu": ["تیز", "تیزی"],  # fast as speed, not fasting
        "correct": "روزہ",
        "issue": "WRONG_TERM: 'fast/fasting' may be mistranslated as 'تیز' (speed) instead of 'روزہ'",
    },
    {
        "english_trigger": "alms",
        "bad_urdu": ["خیرات کے لیے"],
        "correct": "زکوٰۃ",
        "issue": "WRONG_TERM: 'alms/zakat' should be 'زکوٰۃ'",
    },
    {
        "english_trigger": "pilgrimage",
        "bad_urdu": ["زیارت", "سفر"],
        "correct": "حج",
        "issue": "WRONG_TERM: 'pilgrimage' should be 'حج'",
    },
]

# Prophet references in English
PROPHET_ENGLISH_REFS = [
    "prophet", "messenger of allah", "allah's messenger",
    "the messenger", "(ﷺ)", "pbuh",
]

# Urdu honorific for Prophet
PROPHET_URDU_HONORIFIC = "صلی اللہ علیہ وسلم"


# ─── Check Functions ──────────────────────────────────────────────────

def check_missing(h):
    """Check if English exists but Urdu is empty."""
    if h.get("english", "").strip() and not h.get("urdu", "").strip():
        return {"severity": "FAIL", "issue": "MISSING: Has English but no Urdu translation"}
    return None


def check_length_ratio(h):
    """Check if Urdu length is reasonable compared to English."""
    english = h.get("english", "").strip()
    urdu = h.get("urdu", "").strip()
    if not english or not urdu:
        return None

    en_len = len(english)
    ur_len = len(urdu)

    # Urdu is typically 0.6x to 2.5x the length of English
    ratio = ur_len / max(en_len, 1)

    if ratio < 0.25:
        return {
            "severity": "FAIL",
            "issue": f"TOO_SHORT: Urdu is only {ratio:.0%} of English length "
                     f"({ur_len} vs {en_len} chars) — likely incomplete",
        }
    if ratio > 4.0:
        return {
            "severity": "WARN",
            "issue": f"TOO_LONG: Urdu is {ratio:.1f}x English length "
                     f"({ur_len} vs {en_len} chars) — possible Arabic isnad leak",
        }
    return None


def check_arabic_leak(h):
    """Check if Arabic isnad patterns leaked into Urdu translation."""
    urdu = h.get("urdu", "").strip()
    if not urdu:
        return None

    for pattern in ARABIC_ISNAD_PATTERNS:
        if pattern in urdu:
            return {
                "severity": "WARN",
                "issue": f"ARABIC_LEAK: Found Arabic pattern '{pattern}' in Urdu text",
            }
    return None


def check_english_leak(h):
    """Check if English words remain in Urdu translation."""
    urdu = h.get("urdu", "").strip().lower()
    if not urdu:
        return None

    found = []
    for word in ENGLISH_LEAK_WORDS:
        if word in urdu:
            found.append(word)

    if len(found) >= 3:
        return {
            "severity": "FAIL",
            "issue": f"ENGLISH_LEAK: Found English words in Urdu: {', '.join(found[:5])}",
        }
    elif len(found) >= 1:
        return {
            "severity": "WARN",
            "issue": f"ENGLISH_LEAK: Found English word(s) in Urdu: {', '.join(found[:3])}",
        }
    return None


def check_garbled(h):
    """Check for broken encoding or junk characters."""
    urdu = h.get("urdu", "").strip()
    if not urdu:
        return None

    # Check for replacement characters or encoding issues
    if "�" in urdu or "\\x" in urdu or "\\u" in urdu:
        return {
            "severity": "FAIL",
            "issue": "GARBLED: Urdu text has broken encoding characters",
        }

    # Check if mostly non-Urdu characters (not Arabic script)
    urdu_chars = sum(1 for c in urdu if '\u0600' <= c <= '\u06FF' or
                     '\uFB50' <= c <= '\uFDFF' or '\uFE70' <= c <= '\uFEFF')
    total_alpha = sum(1 for c in urdu if c.isalpha())

    if total_alpha > 10 and urdu_chars / max(total_alpha, 1) < 0.5:
        return {
            "severity": "FAIL",
            "issue": "GARBLED: Less than 50% Urdu/Arabic script characters",
        }
    return None


def check_wrong_terms(h):
    """Check for known Google Translate mistakes."""
    english = h.get("english", "").strip().lower()
    urdu = h.get("urdu", "").strip()
    if not english or not urdu:
        return None

    issues = []
    for pattern in WRONG_TERM_PATTERNS:
        if pattern["english_trigger"] in english:
            for bad in pattern["bad_urdu"]:
                if bad in urdu:
                    issues.append(pattern["issue"])
                    break

    if issues:
        return {"severity": "WARN", "issue": "; ".join(issues)}
    return None


def check_honorific(h):
    """Check if Prophet's honorific is present when Prophet is mentioned."""
    english = h.get("english", "").strip().lower()
    urdu = h.get("urdu", "").strip()
    if not english or not urdu:
        return None

    prophet_mentioned = any(ref in english for ref in PROPHET_ENGLISH_REFS)

    if prophet_mentioned and PROPHET_URDU_HONORIFIC not in urdu:
        return {
            "severity": "WARN",
            "issue": "NO_HONORIFIC: Prophet mentioned but 'صلی اللہ علیہ وسلم' missing in Urdu",
        }
    return None


def check_newline_break(h):
    """Check if translation has broken newlines from source."""
    urdu = h.get("urdu", "").strip()
    if not urdu:
        return None

    if "\n" in urdu:
        return {
            "severity": "WARN",
            "issue": "NEWLINE_BREAK: Urdu contains line breaks (possible fragmented translation)",
            "fixable": True,
        }
    return None


def check_duplicate(h, urdu_counter):
    """Check if same Urdu text is used for multiple hadiths."""
    urdu = h.get("urdu", "").strip()
    if not urdu or len(urdu) < 30:
        return None

    if urdu_counter[urdu] > 1:
        return {
            "severity": "WARN",
            "issue": f"DUPLICATE: Same Urdu text appears {urdu_counter[urdu]} times",
        }
    return None


# ─── Auto-fix Functions ──────────────────────────────────────────────

def auto_fix(h, issue_text):
    """Try to auto-fix common issues. Returns fixed urdu or None."""
    urdu = h.get("urdu", "").strip()

    # Fix newline breaks
    if "NEWLINE_BREAK" in issue_text:
        return " ".join(urdu.split())

    return None


# ─── Main Processing ─────────────────────────────────────────────────

def process_collection(slug, severity_filter=None, fix_auto=False):
    """Run all QA checks on a collection."""
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    raw_file = os.path.join(BASE_DIR, "output", "raw", f"{slug}.json")

    if not os.path.exists(raw_file):
        print(f"  ❌ File not found: {raw_file}")
        return None

    with open(raw_file, "r", encoding="utf-8") as f:
        hadiths = json.load(f)

    # Pre-compute duplicate counter
    urdu_counter = Counter(h.get("urdu", "").strip() for h in hadiths
                           if h.get("urdu", "").strip())

    # Run checks
    all_checks = [
        check_missing,
        check_length_ratio,
        check_arabic_leak,
        check_english_leak,
        check_garbled,
        check_wrong_terms,
        check_honorific,
        check_newline_break,
    ]

    results = {
        "total": len(hadiths),
        "has_urdu": sum(1 for h in hadiths if h.get("urdu", "").strip()),
        "pass": 0,
        "warn": 0,
        "fail": 0,
        "issues": [],
        "fixes_applied": 0,
        "issue_counts": defaultdict(int),
    }

    for i, h in enumerate(hadiths):
        hadith_issues = []

        # Run all checks
        for check_fn in all_checks:
            result = check_fn(h)
            if result:
                hadith_issues.append(result)

        # Check duplicates
        dup_result = check_duplicate(h, urdu_counter)
        if dup_result:
            hadith_issues.append(dup_result)

        if not hadith_issues:
            if h.get("urdu", "").strip():
                results["pass"] += 1
            continue

        # Determine worst severity
        severities = [r["severity"] for r in hadith_issues]
        worst = "FAIL" if "FAIL" in severities else "WARN"

        if worst == "FAIL":
            results["fail"] += 1
        else:
            results["warn"] += 1

        # Count issue types
        for issue in hadith_issues:
            issue_type = issue["issue"].split(":")[0].strip()
            results["issue_counts"][issue_type] += 1

        # Filter by severity
        if severity_filter and worst != severity_filter.upper():
            continue

        # Auto-fix if enabled
        if fix_auto:
            for issue in hadith_issues:
                fixed = auto_fix(h, issue["issue"])
                if fixed:
                    hadiths[i]["urdu"] = fixed
                    results["fixes_applied"] += 1

        ref = h.get("reference", f"Hadith #{i+1}")
        results["issues"].append({
            "index": i,
            "reference": ref,
            "severity": worst,
            "issues": [r["issue"] for r in hadith_issues],
            "urdu_preview": h.get("urdu", "")[:80],
        })

    # Save fixes
    if fix_auto and results["fixes_applied"] > 0:
        with open(raw_file, "w", encoding="utf-8") as f:
            json.dump(hadiths, f, ensure_ascii=False, indent=2)

    return results


def print_results(slug, results):
    """Pretty-print QA results."""
    total = results["total"]
    has_urdu = results["has_urdu"]
    missing = total - has_urdu

    print(f"\n  {'═' * 50}")
    print(f"  📊 QA Report: {slug}")
    print(f"  {'═' * 50}")
    print(f"  Total hadiths:   {total}")
    print(f"  Has Urdu:        {has_urdu} ({has_urdu * 100 // max(total, 1)}%)")
    print(f"  Missing Urdu:    {missing}")
    print(f"  ✅ PASS:         {results['pass']}")
    print(f"  ⚠  WARN:         {results['warn']}")
    print(f"  ❌ FAIL:         {results['fail']}")

    if results["fixes_applied"]:
        print(f"  🔧 Auto-fixed:  {results['fixes_applied']}")

    # Issue breakdown
    if results["issue_counts"]:
        print(f"\n  Issue Breakdown:")
        for issue_type, count in sorted(results["issue_counts"].items(),
                                         key=lambda x: -x[1]):
            bar = "█" * min(count * 40 // max(total, 1), 40)
            print(f"    {issue_type:<20} {count:>5}  {bar}")

    # Quality score
    checked = results["pass"] + results["warn"] + results["fail"]
    if checked > 0:
        quality = (results["pass"] + results["warn"]) * 100 // checked
        print(f"\n  📈 Quality Score: {quality}% "
              f"({results['pass'] + results['warn']}/{checked} acceptable)")

    # Show sample issues
    fail_issues = [i for i in results["issues"] if i["severity"] == "FAIL"]
    if fail_issues:
        print(f"\n  🔴 Sample FAIL issues (showing {min(5, len(fail_issues))}/{len(fail_issues)}):")
        for issue in fail_issues[:5]:
            print(f"    {issue['reference']}: {issue['issues'][0]}")
            if issue["urdu_preview"]:
                print(f"      Urdu: {issue['urdu_preview']}...")

    print(f"  {'═' * 50}")


def save_report(all_results, output_dir):
    """Save detailed report to JSON file."""
    report = {
        "summary": {
            "total_hadiths": sum(r["total"] for r in all_results if r),
            "total_pass": sum(r["pass"] for r in all_results if r),
            "total_warn": sum(r["warn"] for r in all_results if r),
            "total_fail": sum(r["fail"] for r in all_results if r),
            "total_fixes": sum(r["fixes_applied"] for r in all_results if r),
        },
        "collections": [],
    }

    for r in all_results:
        if r:
            report["collections"].append({
                "total": r["total"],
                "has_urdu": r["has_urdu"],
                "pass": r["pass"],
                "warn": r["warn"],
                "fail": r["fail"],
                "issue_counts": dict(r["issue_counts"]),
                "issues": r["issues"][:100],  # Top 100 issues per collection
            })

    report_path = os.path.join(output_dir, "qa_report.json")
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    print(f"\n📄 Full report saved: {report_path}")
    return report_path


# ─── CLI ──────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Fast offline QA for Urdu hadith translations (FREE)"
    )
    parser.add_argument(
        "-c", "--collection",
        help="Check a specific collection",
        default=None,
    )
    parser.add_argument(
        "--severity",
        choices=["fail", "warn"],
        help="Show only issues of this severity",
        default=None,
    )
    parser.add_argument(
        "--fix-auto",
        action="store_true",
        help="Auto-fix issues that can be fixed programmatically",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Save detailed report as JSON",
    )
    args = parser.parse_args()

    # Select collections
    if args.collection:
        targets = [c for c in COLLECTIONS if c["slug"] == args.collection]
        if not targets:
            print(f"❌ Unknown: {args.collection}")
            print(f"   Available: {', '.join(c['slug'] for c in COLLECTIONS)}")
            sys.exit(1)
    else:
        targets = COLLECTIONS

    print("=" * 55)
    print("  ⚡ Hadith Translation QA — Fast & Free")
    print("=" * 55)
    print(f"  Mode:        {'CHECK + FIX' if args.fix_auto else 'CHECK'}")
    print(f"  Collections: {', '.join(c['slug'] for c in targets)}")
    if args.severity:
        print(f"  Filter:      {args.severity.upper()} only")
    print("=" * 55)

    all_results = []

    for col in targets:
        print(f"\n📚 Checking: {col['name']}...")
        result = process_collection(
            slug=col["slug"],
            severity_filter=args.severity,
            fix_auto=args.fix_auto,
        )
        if result:
            print_results(col["slug"], result)
            all_results.append(result)

    # Save report
    if args.report and all_results:
        BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        save_report(all_results, BASE_DIR)

    # Overall summary
    if len(all_results) > 1:
        total_p = sum(r["pass"] for r in all_results)
        total_w = sum(r["warn"] for r in all_results)
        total_f = sum(r["fail"] for r in all_results)
        total = total_p + total_w + total_f
        print(f"\n{'═' * 55}")
        print(f"  📊 OVERALL: ✅ {total_p}  ⚠ {total_w}  ❌ {total_f}")
        if total > 0:
            print(f"  📈 Quality: {(total_p + total_w) * 100 // total}%")
        print(f"{'═' * 55}")

    print("\n🎉 QA complete!")


if __name__ == "__main__":
    main()
