# ScanSift

ScanSift is a local web app for asking questions about scanned PDFs. It extracts text from each page, searches the document, and returns a verbatim passage with clickable page citations. The demo, indexing, and search run without API keys or an internet connection after setup.

## Run locally

Install Python 3.10+ and Tesseract with English language data.

- macOS `brew install tesseract`
- Debian or Ubuntu `sudo apt install tesseract-ocr tesseract-ocr-eng`
- Windows Install Tesseract and put the folder containing `tesseract.exe` on PATH.

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

On Windows PowerShell, activate with `.venv\Scripts\Activate.ps1`. Open [http://127.0.0.1:8000](http://127.0.0.1:8000), then select **Open demo handbook** or choose a PDF. Select a source citation to see the corresponding page. The app accepts PDFs up to 15 MB and 40 pages. It keeps up to six indexed documents in memory and clears them when the server stops.

## How it works

1. PyMuPDF reads embedded text and rasterizes scan-like pages for Tesseract OCR.
2. The index normalizes Unicode, repairs line-break hyphenation, and splits text into overlapping passages while preserving page numbers.
3. Keyword mode uses BM25. Hybrid mode combines BM25 with character-trigram TF–IDF cosine search using Reciprocal Rank Fusion. Trigrams can help when OCR or a question contains spelling variations.
4. The app returns an excerpt when the retrieved passages pass a heuristic evidence threshold. It abstains when the threshold is unmet.

The answer is extractive, with no language model required. OCR is configured for English. Excerpts can contain OCR errors, and the evidence threshold can miss paraphrases or select a passage that only partially answers the question.

## Benchmark

```sh
python benchmark.py --csv scansift-benchmark.csv
```

The script regenerates the image-only handbook, runs actual OCR, and compares both retrieval modes on eight answerable questions and three out-of-scope questions. It reports page Hit@3, mean reciprocal rank at 3, expected phrase match in the returned excerpt, and out-of-scope abstention. On the included demo, both modes scored 100% on the three rates and 1.000 MRR@3. This small synthetic dataset does not establish real-world accuracy or an advantage for either retrieval mode.

The project builds on the scanned-document search workflow demonstrated in [PROJECT-9](https://github.com/kjaid0341-creator/PROJECT-9). ScanSift uses original demo material and its own implementation.

## Reproduce the COA notes run

The repository includes the supplied [COA Unit 1 notes](COA_Unit1_Handwritten_Notes.pdf), an evaluation set with 12 answerable questions and three out-of-scope questions, and the [captured terminal output](terminal_output.txt). Credits in the supplied PDF are preserved.

```sh
python run_pipeline.py --force-ocr
```

This command rasterizes and OCRs all 26 pages. Run `python run_pipeline.py` to use the PDF's embedded text with OCR fallback. The stage-by-stage run compares a sparse vector baseline with hybrid BM25 and vector search. The returned answers are excerpts, and the vector index lives in memory. The benchmark reports retrieval, phrase matching, and abstention on the same questions for both modes.
