#!/usr/bin/env python3
"""
Compare questions on a webpage with answers/content in your old assignment files.

Quick start:
    python -m pip install requests beautifulsoup4
    python assignment_matcher.py "https://example.com/test" --assignments ./assignments

Optional support:
    python -m pip install pypdf python-docx

Supported assignment files: .txt, .md, .html, .htm, .pdf (optional pypdf),
.docx (optional python-docx). The script does not submit answers or bypass logins.
If a page requires login, save/export its content and use a local HTML file URL
or paste the text into a .txt file.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    print("Missing packages. Install them with: python -m pip install requests beautifulsoup4")
    raise SystemExit(2)


SUPPORTED = {".txt", ".md", ".html", ".htm", ".pdf", ".docx"}


def clean_text(value: str) -> str:
    value = html.unescape(value or "")
    value = re.sub(r"\s+", " ", value)
    return value.strip()


def read_local_file(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md"}:
        return path.read_text(encoding="utf-8", errors="ignore")
    if suffix in {".html", ".htm"}:
        soup = BeautifulSoup(path.read_text(encoding="utf-8", errors="ignore"), "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header"]):
            tag.decompose()
        return soup.get_text(" ", strip=True)
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise RuntimeError("PDF support needs: python -m pip install pypdf")
        return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)
    if suffix == ".docx":
        try:
            from docx import Document
        except ImportError:
            raise RuntimeError("DOCX support needs: python -m pip install python-docx")
        doc = Document(str(path))
        return "\n".join(p.text for p in doc.paragraphs)
    return ""


def load_assignments(folder: Path) -> list[dict]:
    records = []
    for path in sorted(folder.rglob("*")):
        if path.is_file() and path.suffix.lower() in SUPPORTED:
            try:
                text = clean_text(read_local_file(path))
                if text:
                    records.append({"file": str(path), "text": text})
            except Exception as exc:
                print(f"Skipping {path}: {exc}", file=sys.stderr)
    return records


def fetch_page(source: str) -> str:
    parsed = urlparse(source)
    if parsed.scheme in {"", "file"}:
        path = Path(parsed.path if parsed.scheme == "file" else source).expanduser()
        if not path.is_file():
            raise RuntimeError(f"Local HTML file not found: {path}")
        raw = path.read_text(encoding="utf-8", errors="ignore")
    else:
        response = requests.get(
            source,
            headers={"User-Agent": "Mozilla/5.0 (compatible; AssignmentMatcher/1.0)"},
            timeout=25,
        )
        response.raise_for_status()
        raw = response.text

    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer", "header"]):
        tag.decompose()
    return clean_text(soup.get_text(" ", strip=True))


def extract_question_candidates(page_text: str) -> list[str]:
    # Split on common question numbering and sentence boundaries.
    chunks = re.split(
        r"(?:(?<=\s)|^)(?:Q(?:uestion)?\s*)?\d{1,3}\s*[.):\-]\s*",
        page_text,
        flags=re.IGNORECASE,
    )
    candidates = []
    for chunk in chunks:
        chunk = clean_text(chunk)
        if len(chunk) < 25:
            continue
        # Prefer sentence-like chunks ending in ?; otherwise retain numbered blocks.
        sentences = re.split(r"(?<=[?])\s+", chunk)
        for sentence in sentences:
            sentence = clean_text(sentence)
            if len(sentence) >= 25 and ("?" in sentence or len(sentence.split()) >= 8):
                candidates.append(sentence[:1200])
    # Remove near-identical duplicates while preserving order.
    unique = []
    for item in candidates:
        if not any(difflib.SequenceMatcher(None, item.lower(), old.lower()).ratio() > 0.96 for old in unique):
            unique.append(item)
    return unique[:100]


def similarity(a: str, b: str) -> float:
    # Word-level overlap plus sequence similarity; lightweight, no AI/API key required.
    words_a = set(re.findall(r"[a-z0-9]{2,}", a.lower()))
    words_b = set(re.findall(r"[a-z0-9]{2,}", b.lower()))
    overlap = len(words_a & words_b) / max(1, len(words_a | words_b))
    sequence = difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()
    return 0.65 * overlap + 0.35 * sequence


def compare(questions: list[str], assignments: list[dict]) -> list[dict]:
    results = []
    for question in questions:
        best = {"score": 0.0, "file": "", "excerpt": ""}
        for assignment in assignments:
            text = assignment["text"]
            # Compare against windows so a whole assignment does not dilute the match.
            words = text.split()
            q_words = max(8, len(question.split()))
            windows = [" ".join(words[i:i + q_words * 2]) for i in range(0, max(1, len(words)), max(4, q_words))]
            for window in windows:
                score = similarity(question, window)
                if score > best["score"]:
                    best = {
                        "score": score,
                        "file": assignment["file"],
                        "excerpt": window[:500],
                    }
        results.append({
            "question": question,
            "best_match_score": round(best["score"] * 100, 1),
            "assignment_file": best["file"],
            "matching_excerpt": best["excerpt"],
        })
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Match webpage questions against old assignments.")
    parser.add_argument("url", help="Webpage URL or local HTML file path")
    parser.add_argument("--assignments", required=True, help="Folder containing old assignment files")
    parser.add_argument("--out", default="comparison_results", help="Output filename without extension")
    args = parser.parse_args()

    folder = Path(args.assignments).expanduser()
    if not folder.is_dir():
        parser.error(f"Assignments folder does not exist: {folder}")

    print("Fetching webpage...")
    page_text = fetch_page(args.url)
    questions = extract_question_candidates(page_text)
    if not questions:
        print("No question-like text was detected. The page may need JavaScript or login access.")
        print("Try saving the page as HTML, or paste its question text into a local HTML/TXT file.")
        return 1

    print(f"Detected {len(questions)} possible question(s). Reading assignments...")
    assignments = load_assignments(folder)
    if not assignments:
        print("No readable assignment files found. Supported: " + ", ".join(sorted(SUPPORTED)))
        return 1

    results = compare(questions, assignments)
    json_path = Path(args.out).with_suffix(".json")
    csv_path = Path(args.out).with_suffix(".csv")
    json_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    print(f"\nDone. Results saved to:\n  {json_path.resolve()}\n  {csv_path.resolve()}")
    print("\nTop matches:")
    for row in sorted(results, key=lambda r: r["best_match_score"], reverse=True)[:10]:
        print(f"- {row['best_match_score']:5.1f}% | {row['assignment_file'] or 'No match'}")
        print(f"  {row['question'][:180]}")
    print("\nNote: similarity is a text-match estimate, not proof that an answer is correct.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
