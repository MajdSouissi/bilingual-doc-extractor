# Bilingual (Arabic/French) Tunisian Invoice Extraction Service

Lean document extraction service converting clean and degraded/photographed Tunisian bilingual invoices into schema-validated JSON (`InvoiceData`), running deterministic fiscal/arithmetic checks, routing uncertain extractions to an SQLite-backed human-review queue, and benchmarking an **OCR + LLM** pipeline against a **Vision-Language Model (VLM)** pipeline locally on a 6 GB VRAM GPU via Ollama.

## Architecture

```mermaid
flowchart LR
    IMG["Invoice Image (PNG/JPG)"] --> SPLIT{"Pipeline Selection"}
    SPLIT -->|"ocr_llm"| OCR["PaddleOCR (ar + fr/latin)\nPP-OCRv5_mobile_det + arabic_PP-OCRv5_mobile_rec"]
    OCR -->|"OCR lines + mean conf"| LLM["Ollama qwen2.5:3b\n(JSON Schema Mode)"]
    SPLIT -->|"vlm"| VLM["Ollama qwen2.5vl:3b\n(Direct Image + Wrapper Schema)"]
    LLM --> SCHEMA["Pydantic v2 Validation\n(InvoiceData)"]
    VLM --> SCHEMA
    SCHEMA --> VAL["Deterministic Validators\nHT + TVA == TTC, Line Sums,\nISO Date, 5-Segment Matricule Fiscal"]
    VAL --> ROUTER{"Confidence Router\nconf >= 0.85 & 0 critical flags\n& schema_valid?"}
    ROUTER -->|"Yes"| AUTO["AUTO_APPROVED\n(SQLite)"]
    ROUTER -->|"No"| REVIEW["NEEDS_REVIEW\n(SQLite -> Streamlit Review UI)"]
    REVIEW -->|"Human Correction"| HUMAN["APPROVED_BY_HUMAN\n(SQLite)"]
```

## Benchmark Results (`ocr_llm` vs `vlm`)

Evaluated across **20 synthetic bilingual Tunisian invoices** (`7` French-dominant, `7` Arabic-dominant, `6` side-by-side bilingual; rendered via HTML/CSS + Playwright) on both `clean` and smartphone-degraded (`degraded`) splits using an **NVIDIA RTX 3050 6 GB Laptop GPU** (`qwen2.5:3b` and `qwen2.5vl:3b`):

| Pipeline | Split | Docs | Schema Validity | Math Pass | Key-Field Accuracy | Edge-Case Catch | Auto-Approved | Needs Review | Avg Latency (s/doc) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `ocr_llm` | `clean` | 20 | 100.0% | 45.0% | 80.0% | 3/3 (100.0%) | 30.0% | 70.0% | 14.25 |
| `ocr_llm` | `degraded` | 20 | 100.0% | 15.0% | 57.5% | 3/3 (100.0%) | 5.0% | 95.0% | 13.00 |
| `vlm` | `clean` | 20 | 100.0% | 30.0% | 74.2% | 3/3 (100.0%) | 20.0% | 80.0% | 28.51 |
| `vlm` | `degraded` | 20 | 100.0% | 15.0% | 55.8% | 3/3 (100.0%) | 10.0% | 90.0% | 28.25 |

### Key-Field Exact Match Breakdown

| Pipeline | Split | `invoice_number` | `issue_date` | `vendor_tax_id` | `subtotal_ht` | `tax_tva` | `total_ttc` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `ocr_llm` | `clean` | 95.0% | 100.0% | 55.0% | 65.0% | 90.0% | 75.0% |
| `ocr_llm` | `degraded` | 100.0% | 80.0% | 15.0% | 45.0% | 55.0% | 50.0% |
| `vlm` | `clean` | 85.0% | 100.0% | 55.0% | 45.0% | 95.0% | 65.0% |
| `vlm` | `degraded` | 55.0% | 100.0% | 20.0% | 35.0% | 80.0% | 45.0% |

### Key Findings & Error Analysis
- **Why `ocr_llm` outperformed `vlm` on 6 GB VRAM:** Decoupling detection/recognition (`PaddleOCR` on CPU) from structured parsing (`qwen2.5:3b` on GPU) ran **~2x faster** (`14.25 s` vs `28.51 s` clean; `13.00 s` vs `28.25 s` degraded) and achieved higher key-field accuracy (`80.0%` vs `74.2%` clean; `57.5%` vs `55.8%` degraded) and clean math pass rate (`45.0%` vs `30.0%`). At 3B scale, `qwen2.5vl:3b` spends substantial capacity encoding high-resolution bilingual document tokens and more often omits or misreads space-separated thousands digits.
- **Why `vendor_tax_id` drops sharply on degraded documents (`55% -> 15–20%`):** Tunisian Matricule Fiscal strings (`NNNNNNN/X/[ABPDN]/[MCPNE]/NNN`) combine dense 7-digit prefixes, `/` delimiters, and adjacent Arabic labels (`المعرف الجبائي`). Under blur, skew (`±3°`), and JPEG compression at the `736 px` mobile detection cap, single digits or slashes are occasionally dropped (e.g., `1663410/Y/A/M/000` misread as `16341/R/A/M/00`).
- **100% Edge-Case Catch Rate:** The deterministic validator + `0.85` confidence router caught `3/3 (100.0%)` intentional edge cases (`invoice_18` `TOTAL_MISMATCH`, `invoice_19` `INVALID_TAX_ID`, `invoice_20` `LINE_ITEMS_SUM_MISMATCH`) across every pipeline and split, and routed `90–95%` of degraded extractions to `NEEDS_REVIEW`.

## Project Structure

```text
bilingual-doc-extractor/
├── app/
│   ├── main.py              # FastAPI app (/health, /extract, /reviews, /reviews/{id}/resolve, /uploads)
│   ├── schemas.py           # Strict Pydantic v2 InvoiceData, ExtractionResult, and API models
│   ├── validators.py        # Deterministic math, ISO date, and 5-segment Matricule Fiscal checks
│   ├── router.py            # Confidence (< 0.85) + critical flag routing logic
│   ├── db.py                # sqlite3 persistence for extraction jobs and human reviews
│   └── pipelines/
│       ├── ocr_llm.py       # Pipeline A: PaddleOCR (ar + fr/latin) -> Ollama qwen2.5:3b
│       └── vlm.py           # Pipeline B: Direct VLM via Ollama qwen2.5vl:3b
├── ui/
│   └── review_app.py        # Streamlit UI (Extract tab + side-by-side NEEDS_REVIEW editor)
├── scripts/
│   ├── generate_data.py     # Generates 20 synthetic bilingual Tunisian invoices (HTML -> Playwright)
│   ├── degrade_images.py    # Applies realistic smartphone degradations (skew, shadow, blur, noise, JPEG)
│   └── benchmark.py         # Runs OCR+LLM vs VLM benchmark and writes benchmark_results.md
├── tests/
│   ├── test_validators.py
│   ├── test_router.py
│   ├── test_pipelines.py
│   └── test_api.py
├── Dockerfile
├── docker-compose.yml
├── .github/workflows/ci.yml
└── requirements.txt
```

## Quickstart

### 1. Local `.venv`

1. Ensure Ollama is running on the host with the required models:
   ```bash
   ollama pull qwen2.5:3b
   ollama pull qwen2.5vl:3b
   ```
2. Create and activate a virtual environment, then install dependencies:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   playwright install chromium
   ```
3. Run tests and linting:
   ```powershell
   ruff check app tests scripts ui
   pytest -v
   ```
4. Start the FastAPI backend and Streamlit review UI in separate terminals:
   ```powershell
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   streamlit run ui/review_app.py --server.port 8501
   ```
5. (Optional) Regenerate synthetic data or rerun the benchmark:
   ```powershell
   python scripts/generate_data.py
   python scripts/degrade_images.py
   python scripts/benchmark.py
   ```

### 2. Docker Compose (with Host Ollama)

```bash
docker compose up --build
```

- FastAPI docs: `http://localhost:8000/docs`
- Streamlit Review UI: `http://localhost:8501`
- Connects to host Ollama at `http://host.docker.internal:11434`.
