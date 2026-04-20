#!/usr/bin/env python3
"""Resume Optimizer CLI — matches a resume PDF against a job description using Claude."""

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import pdfplumber
from anthropic import Anthropic
from dotenv import load_dotenv

load_dotenv()

OUTPUT_DIR = Path("output")

SYSTEM_PROMPT = """\
You are an expert resume coach and technical recruiter with 15 years of experience.
Your job is to analyze a resume against a job description and give precise, \
actionable feedback.

Rules:
- Preserve the candidate's authentic voice in all edits — no generic corporate speak.
- Bullet edits must be surgical: swap weak verbs, add missing metrics, inject keywords. \
Keep the same sentence structure where possible.
- Be direct and specific. No filler praise.
- Output ONLY valid Markdown in the exact structure requested.
"""

ANALYSIS_PROMPT = """\
Analyze the resume below against the job description and return your response in \
this exact Markdown structure — no extra sections, no preamble:

## Match Score
X/10 — one sentence explaining the score.

## ATS Compatibility Score
X/10 — one line rationale.
- ✅ or ❌ Standard section headers (Experience, Education, Skills) present
- ✅ or ❌ Contact info (name, email, phone) present
- ✅ or ❌ Job title mirrored in resume
- ✅ or ❌ No tables, columns, or graphics detected
- ✅ or ❌ Exact-match keyword from job description found — or: Missing exact-match keyword: "<keyword>"

## Top 5 Missing Keywords
1. `keyword` — why it matters for this role
2. `keyword` — why it matters for this role
3. `keyword` — why it matters for this role
4. `keyword` — why it matters for this role
5. `keyword` — why it matters for this role

## 5 Surgical Bullet Edits
For each edit, show the original line and the improved version.

**Edit 1**
- Before: <exact original bullet>
- After:  <improved bullet that preserves voice>

**Edit 2**
- Before: <exact original bullet>
- After:  <improved bullet that preserves voice>

**Edit 3**
- Before: <exact original bullet>
- After:  <improved bullet that preserves voice>

**Edit 4**
- Before: <exact original bullet>
- After:  <improved bullet that preserves voice>

**Edit 5**
- Before: <exact original bullet>
- After:  <improved bullet that preserves voice>

## Quick Win
One high-impact change the candidate can make in under 10 minutes.

---

<job_description>
{job_description}
</job_description>

<resume>
{resume_text}
</resume>
"""


def extract_match_score(markdown: str) -> int:
    """Parse the match score integer from the markdown analysis."""
    m = re.search(r'##\s+Match Score\s+(\d+)\s*/\s*10', markdown)
    return int(m.group(1)) if m else 0


def extract_ats_score(markdown: str) -> int:
    """Parse the ATS compatibility score integer from the markdown analysis."""
    m = re.search(r'##\s+ATS Compatibility Score\s+(\d+)\s*/\s*10', markdown)
    return int(m.group(1)) if m else 0


def extract_pdf_text(pdf_path: Path) -> str:
    """Extract all text from a PDF file using pdfplumber."""
    text_parts = []
    with pdfplumber.open(pdf_path) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    if not text_parts:
        print(f"Warning: no text extracted from {pdf_path}", file=sys.stderr)
    return "\n\n".join(text_parts)


AUTH_PATTERNS = [
    "ITAR",
    "Must be U.S. citizen",
    "U.S. citizen or national",
    "Lawful permanent resident",
    "Security clearance required",
    "Export control",
]


def check_auth_warning(job_description: str) -> str | None:
    """Return the first work-authorization phrase found in the JD, or None."""
    jd_lower = job_description.lower()
    for phrase in AUTH_PATTERNS:
        if phrase.lower() in jd_lower:
            return phrase
    return None


def run_analysis(resume_text: str, job_description: str) -> tuple[str, str | None]:
    """Send resume + JD to Claude and return (markdown_analysis, auth_warning_phrase)."""
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError("ANTHROPIC_API_KEY not set. Add it to a .env file or export it.")

    client = Anthropic(api_key=api_key)

    prompt = ANALYSIS_PROMPT.format(
        job_description=job_description,
        resume_text=resume_text,
    )

    auth_warning = check_auth_warning(job_description)

    print("Analyzing with Claude... ", end="", flush=True)

    # Stream so the user sees progress on long resumes
    full_response = ""
    with client.messages.stream(
        model="claude-sonnet-4-5",
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        for text in stream.text_stream:
            full_response += text

    print("done.")
    return full_response, auth_warning


def save_output(analysis: str, resume_path: Path, jd_path: Path) -> Path:
    """Save the markdown analysis to the output folder and return the file path."""
    OUTPUT_DIR.mkdir(exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = resume_path.stem.replace(" ", "_")
    out_file = OUTPUT_DIR / f"{stem}_analysis_{timestamp}.md"

    header = f"""\
# Resume Analysis
- **Resume:** `{resume_path.name}`
- **Job Description:** `{jd_path.name}`
- **Generated:** {datetime.now().strftime("%Y-%m-%d %H:%M")}

---

"""
    out_file.write_text(header + analysis, encoding="utf-8")
    return out_file


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Optimize a resume against a job description using Claude.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python resume_optimizer.py resume.pdf job.txt
  python resume_optimizer.py ~/docs/my_resume.pdf ~/jobs/senior_eng.txt
        """,
    )
    parser.add_argument("resume", type=Path, help="Path to the resume PDF")
    parser.add_argument("job_description", type=Path, help="Path to the job description .txt file")
    args = parser.parse_args()

    resume_path: Path = args.resume
    jd_path: Path = args.job_description

    # Validate inputs
    if not resume_path.exists():
        sys.exit(f"Error: resume not found: {resume_path}")
    if resume_path.suffix.lower() != ".pdf":
        sys.exit(f"Error: resume must be a PDF file, got: {resume_path.suffix}")
    if not jd_path.exists():
        sys.exit(f"Error: job description file not found: {jd_path}")

    print(f"Resume:          {resume_path}")
    print(f"Job Description: {jd_path}")

    print("Extracting text from PDF...")
    resume_text = extract_pdf_text(resume_path)
    if not resume_text.strip():
        sys.exit("Error: could not extract any text from the PDF. Is it a scanned image?")

    job_description = jd_path.read_text(encoding="utf-8").strip()
    if not job_description:
        sys.exit("Error: job description file is empty.")

    analysis, auth_warning = run_analysis(resume_text, job_description)

    if auth_warning:
        print(f"\n⚠️  Work Authorization Alert: '{auth_warning}' detected in job description.")

    out_file = save_output(analysis, resume_path, jd_path)
    print(f"\nOutput saved → {out_file}\n")

    print(analysis)


if __name__ == "__main__":
    main()
