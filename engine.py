"""PDF extraction, sparse retrieval, and cited passage selection."""

from collections import Counter
from dataclasses import dataclass
from math import log, sqrt
import os
import re
import subprocess
from threading import Lock
import unicodedata

import pymupdf

MAX_PAGES = 40
MAX_UPLOAD = 15 * 1024 * 1024
PDF_LOCK = Lock()
STOP = set("""
a about after an and are as at be before by can could did do does for from had has
have how i if in into is it me of on or our should that the their them there these
they this to use was were what when where which who whom why will with would you your
""".split())
REFUSAL = "I couldn't find enough evidence in this document to answer that."


def words(text):
    return [
        word for word in re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", text).casefold())
        if len(word) > 1 and word not in STOP
    ]


def trigrams(tokens):
    features = Counter()
    for word in tokens:
        padded = f"^{word}$"
        features.update(padded[i:i + 3] for i in range(len(padded) - 2))
    return features


def unit_vector(features, weights):
    vector = {term: value * weights[term] for term, value in features.items() if term in weights}
    norm = sqrt(sum(value * value for value in vector.values())) or 1
    return {term: value / norm for term, value in vector.items()}


def extract_pdf(pdf, force_ocr=False):
    pages = []
    with PDF_LOCK, pymupdf.open(stream=pdf, filetype="pdf") as document:
        if document.needs_pass:
            raise ValueError("Unlock the PDF before opening it.")
        if not 1 <= len(document) <= MAX_PAGES:
            raise ValueError(f"Open a PDF with 1 to {MAX_PAGES} pages.")
        for page in document:
            text = page.get_text(sort=True).strip()
            mode = "Embedded text"
            if force_ocr or len(re.findall(r"\w", text)) < 30:
                scale = min(3, 2400 / max(page.rect.width, page.rect.height, 1))
                pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csGRAY)
                try:
                    result = subprocess.run(
                        ["tesseract", "stdin", "stdout", "-l", "eng"],
                        input=pixels.tobytes("png"), capture_output=True, timeout=20, check=True,
                        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
                    )
                except FileNotFoundError as error:
                    raise ValueError("Install Tesseract to read scanned pages.") from error
                except (subprocess.TimeoutExpired, subprocess.CalledProcessError) as error:
                    raise ValueError(f"OCR failed on page {page.number + 1}.") from error
                text = result.stdout.decode("utf-8", errors="replace").strip()
                mode = "OCR"
            pages.append((text, mode))
    return pages


def preview(pdf, page_number):
    with PDF_LOCK, pymupdf.open(stream=pdf, filetype="pdf") as document:
        page = document[page_number - 1]
        scale = min(2, 1200 / max(page.rect.width, page.rect.height, 1))
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale)).tobytes("png")


@dataclass(frozen=True)
class Passage:
    page: int
    text: str


def clean_pages(pages):
    lines_by_page = []
    for text, _ in pages:
        text = unicodedata.normalize("NFKC", text)
        text = re.sub(r"\u00ad[ \t]*\n[ \t]*", "", text).replace("\u00ad", "")
        text = re.sub(r"(\w)-\n(?=\w)", r"\1", text)
        lines_by_page.append([" ".join(line.split()) for line in text.splitlines()])

    def margin_key(line):
        return re.sub(r"page \d+\s*$", "page", line.casefold())

    repeat_counts = Counter(
        key for lines in lines_by_page
        for key in {margin_key(line) for line in lines[:2] + lines[-2:] if line}
    )
    repeated = {key for key, count in repeat_counts.items() if count >= 3}
    cleaned = []
    for lines, (_, mode) in zip(lines_by_page, pages):
        kept = [
            line for i, line in enumerate(lines)
            if not re.fullmatch(r"page \d+(?: of \d+)?", line, re.IGNORECASE)
            and not ((i < 2 or i >= len(lines) - 2) and margin_key(line) in repeated)
        ]
        cleaned.append(("\n".join(kept).strip(), mode))
    return cleaned


def passages_for(page, text):
    for block in re.split(r"\n\s*\n", text):
        tokens = block.split()
        if len(tokens) < 4:
            continue
        for start in range(0, len(tokens), 65):
            yield Passage(page, " ".join(tokens[start:start + 85]))
            if start + 85 >= len(tokens):
                break


class Index:
    def __init__(self, pages):
        self.modes = [mode for _, mode in pages]
        self.passages = [passage for number, (text, _) in enumerate(clean_pages(pages), 1)
                         for passage in passages_for(number, text)]
        if not self.passages:
            raise ValueError("No readable passages were found in this PDF.")
        self.counts = [Counter(words(passage.text)) for passage in self.passages]
        self.lengths = [counts.total() for counts in self.counts]
        self.average = sum(self.lengths) / len(self.lengths) or 1
        self.term_idf = self.idf(self.counts)
        grams = [trigrams(counts.elements()) for counts in self.counts]
        self.gram_idf = self.idf(grams)
        self.vectors = [unit_vector(features, self.gram_idf) for features in grams]

    @staticmethod
    def idf(rows):
        frequency = Counter(term for row in rows for term in row)
        return {term: log(1 + (len(rows) - total + 0.5) / (total + 0.5))
                for term, total in frequency.items()}

    def search(self, question, mode="hybrid", limit=3):
        terms = set(words(question))
        vector = unit_vector(trigrams(terms), self.gram_idf)
        keyword, fuzzy = {}, {}
        for i, (counts, length, passage_vector) in enumerate(zip(self.counts, self.lengths, self.vectors)):
            norm = 1.5 * (0.25 + 0.75 * length / self.average)
            keyword[i] = sum(self.term_idf[term] * 2.5 * counts[term] / (counts[term] + norm)
                             for term in terms.intersection(counts))
            fuzzy[i] = sum(weight * passage_vector.get(term, 0) for term, weight in vector.items())
        if mode in ("keyword", "vector"):
            scores = keyword if mode == "keyword" else fuzzy
            ranked = sorted((i for i in scores if scores[i] > 0), key=scores.get, reverse=True)
        else:
            fused = Counter()
            for scores in (keyword, fuzzy):
                order = sorted(scores, key=scores.get, reverse=True)
                for rank, i in enumerate((i for i in order if scores[i] > 0), 1):
                    fused[i] += 1 / (60 + rank)
            ranked = sorted(fused, key=fused.get, reverse=True)
        return [(self.passages[i], len(terms.intersection(self.counts[i])),
                 fuzzy[i], len(terms)) for i in ranked[:limit]]

    def answer(self, question, mode="hybrid"):
        matches = self.search(question, mode)
        evidence = []
        for passage, overlap, similarity, size in matches:
            exact = overlap >= min(size, max(2, (size + 1) // 2))
            fuzzy = mode in ("hybrid", "vector") and similarity >= 0.43 and overlap >= 1
            if (exact or fuzzy) and not (passage.text.endswith("?") and len(passage.text.split()) <= 16):
                evidence.append({"page": passage.page, "text": passage.text})
        return {"answer": evidence[0]["text"] if evidence else REFUSAL,
                "sources": evidence, "found": bool(evidence)}
