"""Print the ScanSift indexing, retrieval, and evaluation stages."""

import argparse
import csv
from pathlib import Path
from statistics import mean
from time import perf_counter

from benchmark import CASES as DEMO_CASES
from demo import demo_pdf
from engine import Index, clean_pages, extract_pdf

ROOT = Path(__file__).resolve().parent
MODES = [("vector", "Naive RAG (vector only)"), ("hybrid", "Hybrid RAG (BM25 + vector + RRF)")]


def load_cases(path):
    with path.open(encoding="utf-8", newline="") as file:
        return [(row["question"], int(row["page"]) if row["page"] else None, row["expected_phrase"])
                for row in csv.DictReader(file)]


def evaluation(index, cases):
    print("Mode                               Hit@3   MRR@3   Match    Abstain   ms/query")
    for mode, name in MODES:
        answerable, refusals, times = [], [], []
        for question, page, phrase in cases:
            start = perf_counter()
            matches = index.search(question, mode)
            result = index.answer(question, mode)
            times.append((perf_counter() - start) * 1000)
            if page is None:
                refusals.append(not result["found"])
                continue
            rank = next((i for i, (passage, *_) in enumerate(matches, 1) if passage.page == page), 0)
            phrase_match = bool(phrase) and phrase.casefold() in result["answer"].casefold()
            answerable.append((bool(rank), 1 / rank if rank else 0, phrase_match))
        hit, mrr, match = map(mean, zip(*answerable))
        print(f"{name:<34} {hit:>6.1%}   {mrr:.3f}   {match:>6.1%}   {mean(refusals):>7.1%}   {mean(times):>8.2f}")
    print("Match = expected phrase in the answer. Abstain = refusal on out-of-scope questions.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pdf", nargs="?", type=Path, default=ROOT / "COA_Unit1_Handwritten_Notes.pdf")
    parser.add_argument("--gold", type=Path, default=ROOT / "coa_questions.csv")
    parser.add_argument("--demo", action="store_true", help="Run the built-in image-only handbook.")
    parser.add_argument("--force-ocr", action="store_true", help="Rasterize and OCR every page.")
    args = parser.parse_args()
    cases = DEMO_CASES if args.demo else load_cases(args.gold)
    if not any(page is None for _, page, _ in cases) or not any(page for _, page, _ in cases):
        parser.error("Include both answerable and out-of-scope questions.")
    pdf = demo_pdf() if args.demo else args.pdf.read_bytes()
    print("STEP 0 | Run info")
    print(f"Document: {'Northline Studio Handbook (demo)' if args.demo else args.pdf.name}")
    print(f"Input size: {len(pdf):,} bytes | Evaluation cases: {len(cases)}")
    print(f"Extraction mode: {'Force OCR on every page' if args.force_ocr else 'Embedded text with per-page OCR fallback'}", flush=True)

    print("\nSTEP 1 | Load & Extract", flush=True)
    pages = extract_pdf(pdf, force_ocr=args.force_ocr)
    ocr_pages = sum(mode == "OCR" for _, mode in pages)
    before = sum(len(text) for text, _ in pages)
    print(f"Pages: {len(pages)} | OCR: {ocr_pages} | Embedded text: {len(pages) - ocr_pages}")
    print(f"Extracted characters: {before:,}")

    print("\nSTEP 2 | Clean")
    clean = clean_pages(pages)
    after = sum(len(text) for text, _ in clean)
    print("Normalized Unicode, repaired line breaks, removed repeated margin lines, and retained page numbers.")
    print(f"Cleaned characters: {after:,}")

    index = Index(pages)
    print("\nSTEP 3 | Chunk")
    print(f"Built {len(index.passages)} page-linked passages, up to 85 words with up to 20 words of overlap.")
    print("\nSTEP 4 | Embed")
    print(f"Computed sparse, normalized character-trigram TF–IDF vectors with {len(index.gram_idf):,} features.")
    print("\nSTEP 5 | Vector store")
    print(f"Indexed {len(index.vectors)} vectors in memory with passage text and source page metadata.")

    answerable = [row for row in cases if row[1] is not None]
    demonstrated = sorted(
        answerable,
        key=lambda row: row[2].casefold() in index.answer(row[0])["answer"].casefold(),
        reverse=True,
    )
    examples = demonstrated[:2] + [next(row for row in cases if row[1] is None)]
    print("\nSTEP 6 | Retrieve")
    for question, _, _ in examples:
        hits = index.search(question, "hybrid")
        ranks = ", ".join(f"Page {passage.page}" for passage, *_ in hits)
        print(f"Q: {question}\n   Hybrid top 3: {ranks or 'None'}")
    print("\nSTEP 7 | Answers")
    for question, _, _ in examples:
        result = index.answer(question, "hybrid")
        citation = f" [Page {result['sources'][0]['page']}]" if result["found"] else ""
        print(f"Q: {question}\nA: {result['answer']}{citation}")
    print("\nSTEP 8 | Evaluation: Naive RAG vs Hybrid RAG")
    evaluation(index, cases)
    print("\nRUN COMPLETE")


if __name__ == "__main__":
    main()
