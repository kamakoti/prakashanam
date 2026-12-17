#!/usr/bin/env python3
"""
Rotate one event page to its next occurrence:

    python3 scripts/rotate_page.py VDSP/RathaSaptami 2027-02-13
    python3 scripts/rotate_page.py VDSP/RathaSaptami 2027-02-13 --dry-run

  1. Saves the page as it stands as <page>-<Kali year of the old date>/
     (or <page>-<old date>/ with --date-suffix). Only its own files are
     copied (index.md, README.md, cover.jpg, ...), never PDFs: the archive
     keeps `folder:` and gets `pdf_ref:`, a commit of this repo whose PDFs
     it links to on github.com (see _includes/script-grid.html).
  2. Sets the new date in <page>/index.md (and the shown en/ta date, when it
     is one plain date), and drops any `pdf_ref:` there.
  3. Lists the lines still to be edited by hand.

pdf_ref defaults to the last commit on origin/main that changed the PDFs of
the page's folder, so run this BEFORE pushing next year's TeX (the script
shows the PDF builds since the old date, to check). If the PDFs have already
moved on, give the right commit with --pdf-ref. Nothing is committed.
"""

import argparse
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

TAMIL_MONTHS = ["ஜனவரி", "பிப்ரவரி", "மார்ச்", "ஏப்ரல்", "மே", "ஜூன்",
                "ஜூலை", "ஆகஸ்ட்", "செப்டம்பர்", "அக்டோபர்", "நவம்பர்", "டிசம்பர்"]
ENGLISH_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

DATE_RE = re.compile(r"^date:[ \t]*(\d{4}-\d{2}-\d{2})[ \t]*$", re.M)
FOLDER_RE = re.compile(r"^folder:[ \t]*[\"']?([^\"'\s]+)[\"']?[ \t]*$", re.M)
PARENT_RE = re.compile(r"^parent:[ \t]*[\"']?([^\"'\s]+)[\"']?[ \t]*$", re.M)
PDF_REF_RE = re.compile(r"^pdf_ref:.*\n", re.M)
ARCHIVE_RE = re.compile(r"-(\d{4}|\d{4}-\d{2}-\d{2})$")
# A displayed date that is one plain date, e.g. "2026-Jan-14" / "2026-ஜன-14"
SHOWN_DATE_RE = re.compile(r"^\s+date:\s*[\"']?\d{4}-[^\s\d/–—~-]+-\d{1,2}[\"']?\s*$")


def git(*args: str, check: bool = True) -> str:
    out = subprocess.run(["git", "-C", str(REPO_ROOT), *args],
                         capture_output=True, text=True)
    if check and out.returncode:
        sys.exit(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return out.stdout.strip() if not out.returncode else ""


def kali_year(d: date) -> int:
    """Kali year, which starts at Mesha Sankranti (taken as 14 April)."""
    return d.year + (3102 if (d.month, d.day) >= (4, 14) else 3101)


def pick_pdf_ref(pdf_dir: str, old: date, given: str | None) -> str:
    git("fetch", "--quiet", "origin")
    if given:
        sha = git("rev-parse", "--verify", f"{given}^{{commit}}")
    else:
        sha = git("log", "-1", "--format=%H", "origin/main", "--", f":(glob){pdf_dir}/*.pdf")
        if not sha:
            sys.exit(f"No PDFs ever committed in {pdf_dir}/; give --pdf-ref")
        since = git("log", "--format=%h %ad %s", "--date=short",
                    f"--since={old} 23:59:59 +0530", "origin/main", "--", f":(glob){pdf_dir}/*.pdf")
        if since:
            print(f"  PDF builds in {pdf_dir}/ after {old} (is the newest still for {old}?):")
            print("\n".join("    " + line for line in since.split("\n")))
    # The link must work on github.com, so the commit must be on origin/main.
    if subprocess.run(["git", "-C", str(REPO_ROOT), "merge-base", "--is-ancestor",
                       sha, "origin/main"]).returncode:
        sys.exit(f"{sha[:10]} is not on origin/main (push it first)")
    if not git("ls-tree", "--name-only", sha, f"{pdf_dir}/", check=False).count(".pdf"):
        sys.exit(f"{sha[:10]} has no PDFs in {pdf_dir}/")
    return sha


def rotate(page: Path, new: date, args) -> None:
    leaf = page.name
    index = page / "index.md"
    if ARCHIVE_RE.search(leaf):
        sys.exit(f"{leaf} looks like an archived page")
    if not index.is_file():
        sys.exit(f"{index} not found")

    text = index.read_text(encoding="utf-8")
    parts = re.match(r"(---\n.*?\n---[ \t]*(?:\n|$))(.*)", text, re.S)
    if not parts:
        sys.exit(f"{index}: no front matter")
    head, body = parts.groups()
    m_date, m_folder, m_parent = DATE_RE.search(head), FOLDER_RE.search(head), PARENT_RE.search(head)
    if not (m_date and m_folder and m_parent):
        sys.exit(f"{index}: needs top-level 'date: YYYY-MM-DD', 'folder:' and 'parent:'")

    old = date.fromisoformat(m_date.group(1))
    if new <= old:
        sys.exit(f"New date {new} is not after the current date {old}")
    suffix = str(old) if args.date_suffix else str(kali_year(old))
    archive = page.with_name(f"{leaf}-{suffix}")
    if archive.exists():
        sys.exit(f"{archive.name} already exists; not overwriting it")

    rel = page.relative_to(REPO_ROOT)
    pdf_dir = f"{m_parent.group(1)}/{m_folder.group(1)}"
    print(f"{rel}: {old} -> {new}" + ("   (dry run)" if args.dry_run else ""))
    if not args.date_suffix and old.month == 4 and 12 <= old.day <= 16:
        print(f"  NOTE: {old} is near Mesha Sankranti; check that Kali year {suffix} is right")
    sha = pick_pdf_ref(pdf_dir, old, args.pdf_ref)
    print(f"  old page saved as {archive.relative_to(REPO_ROOT)}/ with pdf_ref {sha[:10]} "
          f"({git('log', '-1', '--format=%ad %s', '--date=short', sha)})")

    # Archive: same front matter, with pdf_ref after `folder:`.
    old_head = PDF_REF_RE.sub("", head)
    old_head = FOLDER_RE.sub(lambda m: f"{m.group(0)}\npdf_ref: {sha}", old_head, count=1)

    # Current page: new date, no pdf_ref, everything else as it was.
    new_lines, todo, lang = [], [], None
    cur = PDF_REF_RE.sub("", DATE_RE.sub(f"date: {new}", head, count=1))
    for n, line in enumerate(cur.split("\n"), 1):
        if m := re.match(r"\s+(en|ta):\s*$", line):
            lang = m.group(1)
        elif lang and re.match(r"\s+date:", line):
            if SHOWN_DATE_RE.match(line):
                month = (ENGLISH_MONTHS if lang == "en" else TAMIL_MONTHS)[new.month - 1]
                indent = line[:len(line) - len(line.lstrip())]
                line = f'{indent}date: "{new.year}-{month}-{new.day}"'
            else:
                todo.append((n, line))
        elif lang and re.match(r"\s+tithi:", line):
            todo.append((n, line))
        new_lines.append(line)

    if not args.dry_run:
        archive.mkdir()
        for f in page.iterdir():
            if f.is_file() and f.suffix.lower() != ".pdf":
                shutil.copy2(f, archive / f.name)
        (archive / "index.md").write_text(old_head + body, encoding="utf-8")
        index.write_text("\n".join(new_lines) + body, encoding="utf-8")

    print("  Now edit:")
    for n, line in todo:
        print(f"    {rel}/index.md:{n}: {line.strip()}")
    print(f"    {rel}/index.md: desc / simple_title, if they change")
    print(f"    {rel}/README.md: anything specific to the old occurrence")


def main() -> None:
    ap = argparse.ArgumentParser(description="Archive an event page and set its next date.")
    ap.add_argument("page", help="page folder, e.g. VDSP/RathaSaptami")
    ap.add_argument("date", type=date.fromisoformat, help="new date, YYYY-MM-DD")
    ap.add_argument("--date-suffix", action="store_true",
                    help="name the archive <page>-<old date> instead of <page>-<Kali year>")
    ap.add_argument("--pdf-ref", metavar="COMMIT",
                    help="commit whose PDFs the archive should show (default: last PDF build)")
    ap.add_argument("--dry-run", action="store_true", help="show what would happen, change nothing")
    args = ap.parse_args()
    page = (REPO_ROOT / args.page).resolve()
    if REPO_ROOT not in page.parents:
        sys.exit(f"{args.page} is not inside {REPO_ROOT}")
    rotate(page, args.date, args)


if __name__ == "__main__":
    main()
