#!/usr/bin/env python3
"""Extract questions from a public assignment page and ask an LLM to solve them."""

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import List, Dict

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv
from openai import OpenAI

SYSTEM_PROMPT = """You are an expert problem-solving assistant for the IIT Madras
Tools in Data Science course.

Solve each assignment question independently. Do not assume that previous
assignments contain the answer. Read the complete question, including code,
tables, constraints, and required output format.

For each question:
- Work out the solution carefully before answering.
- For calculations, show the method and verify the result.
- For programming tasks, provide runnable code and explain how to use it.
- For data-analysis tasks, identify the data needed. Do not invent missing data.
- If the question depends on a live website, external data, credentials, or a
  file that was not supplied, clearly identify that dependency. Do not pretend
  you accessed it.
- Follow the question's exact answer format.
- Never fabricate facts, outputs, URLs, or execution results.
- If you cannot determine a reliable answer, say what is missing.

Return valid JSON matching this structure:
{
  "answers": [
    {
      "question_number": 1,
      "question": "...",
      "final_answer": "...",
      "explanation": "...",
      "confidence": "high|medium|low",
      "status": "solved|needs_input|unable_to_solve"
    }
  ],
  "overall_notes": "..."
}
"""

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; GA-Solver/1.0; +https://example.com)"
}

def fetch_html(url: str, timeout: int = 30) -> str:
    """Try ordinary HTTP first, then Playwright for JavaScript-rendered pages."""
    response = requests.get(url, headers=HEADERS, timeout=timeout)
    response.raise_for_status()
    html = response.text

    # If the page contains substantial text, use the simpler HTTP response.
    soup = BeautifulSoup(html, "html.parser")
    visible_text = soup.get_text(" ", strip=True)
    if len(visible_text) > 500:
        return html

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return html

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(url, wait_until="networkidle", timeout=60000)
        page.wait_for_timeout(1500)
        rendered = page.content()
        browser.close()
        return rendered

def clean_text(value: str) -> str:
    value = value.replace("\xa0", " ")
    value = re.sub(r"[ \t]+", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()

def extract_questions(html: str) -> List[Dict[str, str]]:
    """Extract likely question blocks while preserving their text and code."""
    soup = BeautifulSoup(html, "html.parser")

    for tag in soup(["script", "style", "noscript", "svg", "nav", "footer"]):
        tag.decompose()

    candidates = []
    selectors = [
        "article", ".question", "[class*='question']",
        "[id*='question']", "li", "section"
    ]
    for selector in selectors:
        for node in soup.select(selector):
            text = clean_text(node.get_text("\n", strip=True))
            if len(text) >= 25:
                candidates.append((node, text))

    # Prefer the most specific question-like blocks; remove nested duplicates.
    selected = []
    seen = set()
    for node, text in sorted(candidates, key=lambda item: len(item[1])):
        if text in seen:
            continue
        if any(text in existing for existing in seen):
            continue
        if re.search(r"(?i)(question|problem|task)\s*\d*|^\s*\d+[\).:]\s", text):
            selected.append(text)
            seen.add(text)

    if not selected:
        main = soup.select_one("main") or soup.body or soup
        text = clean_text(main.get_text("\n", strip=True))
        # A fallback is deliberately conservative: return the page text as one
        # item rather than silently inventing question boundaries.
        if text:
            selected = [text]

    return [
        {"question_number": i + 1, "question": text}
        for i, text in enumerate(selected)
    ]

def solve_questions(questions: List[Dict[str, str]], model: str) -> Dict:
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is missing. Add it to your .env file.")

    client = OpenAI(api_key=api_key)
    payload = json.dumps(questions, ensure_ascii=False, indent=2)

    response = client.chat.completions.create(
        model=model,
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content":
                "Solve the following questions extracted from this assignment page. "
                "Treat each as an independent problem. Here is the extracted content:\n"
                + payload}
        ],
    )
    content = response.choices[0].message.content
    try:
        return json.loads(content)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"The model did not return valid JSON: {exc}\n{content}")

def main():
    load_dotenv()
    parser = argparse.ArgumentParser(
        description="Extract questions from an assignment URL and solve them with an LLM."
    )
    parser.add_argument("url", help="Public assignment webpage URL")
    parser.add_argument("--model", default=os.getenv("OPENAI_MODEL", "gpt-4.1-mini"),
                        help="OpenAI model name (default: OPENAI_MODEL or gpt-4.1-mini)")
    parser.add_argument("--output", default="answers.json",
                        help="Output JSON filename (default: answers.json)")
    args = parser.parse_args()

    if not args.url.startswith(("http://", "https://")):
        parser.error("URL must start with http:// or https://")

    try:
        print(f"Fetching: {args.url}")
        html = fetch_html(args.url)
        questions = extract_questions(html)
        if not questions:
            raise RuntimeError("No readable page content or questions were found.")

        print(f"Extracted {len(questions)} question block(s).")
        print(f"Sending questions to model: {args.model}")
        result = solve_questions(questions, args.model)
        result["source_url"] = args.url
        result["model"] = args.model
        result["extracted_question_count"] = len(questions)

        output_path = Path(args.output)
        output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2),
                               encoding="utf-8")
        print(f"Finished. Results saved to: {output_path.resolve()}")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except requests.RequestException as exc:
        print(f"Website fetch failed: {exc}", file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
