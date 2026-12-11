"""Measure page retrieval and abstention on the demo's OCR output."""

import argparse
import csv
from pathlib import Path
from statistics import mean

from demo import EXAMPLES, demo_pdf
from engine import Index, extract_pdf

CASES = [
    (EXAMPLES[0], 2, "24 hours"),
    (EXAMPLES[1], 3, "pinch rollers"),
    (EXAMPLES[2], 4, "seven calendar days"),
    ("When does the front desk close?", 1, "6:00 p.m."),
    ("What do first-time members need to collect a badge?", 1, "photo ID"),
    ("How soon before the start should I cancel a resin printer reservation?", 2, "four hours"),
    ("What should I include when reporting an equipment fault?", 3, "machine number"),
    ("Where do large format paper rolls belong?", 4, "next to the cutting table"),
    ("What is the studio Wi-Fi password?", None, None),
    ("Who won the 2018 football championship?", None, None),
    ("Can I get reimbursed for train tickets?", None, None),
]


def evaluate(index, mode):
    for question, page, expected in CASES:
        matches = index.search(question, mode)
        rank = next((rank for rank, (passage, *_) in enumerate(matches, 1) if passage.page == page), 0)
        response = index.answer(question, mode)
        found_phrase = expected is not None and expected.casefold() in response["answer"].casefold()
        yield {
            "mode": mode, "question": question, "expected_page": page,
            "page_rank": rank, "phrase_in_answer": found_phrase, "abstained": not response["found"],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, help="Optional destination for per-question results.")
    args = parser.parse_args()
    index = Index(extract_pdf(demo_pdf()))
    rows = []
    print("Mode       Hit@3     MRR@3     Phrase match     Out-of-scope abstention")
    for mode in ("keyword", "hybrid"):
        results = list(evaluate(index, mode))
        rows.extend(results)
        answerable = [row for row in results if row["expected_page"] is not None]
        out_of_scope = [row for row in results if row["expected_page"] is None]
        hit = mean(bool(row["page_rank"]) for row in answerable)
        mrr = mean(1 / row["page_rank"] if row["page_rank"] else 0 for row in answerable)
        phrase = mean(row["phrase_in_answer"] for row in answerable)
        abstention = mean(row["abstained"] for row in out_of_scope)
        print(f"{mode:<10} {hit:>6.1%}   {mrr:>7.3f}   {phrase:>12.1%}   {abstention:>23.1%}")
    if args.csv:
        with args.csv.open("w", encoding="utf-8", newline="") as file:
            writer = csv.DictWriter(file, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


if __name__ == "__main__":
    main()
