# Extraction Evals

## Invoice eval through the API

Run the service with Vision and an LLM provider configured and
`ANALYZE_ENABLED=true`. From the repo root, run:

```bash
python -m evals.run_invoice_eval --base-url http://127.0.0.1:8080
```

Set `OCR_EVAL_API_KEY` in your environment when the service requires an API key.
Use the HTTPS URL for remote staging. The runner sends the generated files to
the endpoint, and the configured providers may bill for processing them.

The eight default cases include printed invoices, a blurred photo, deliberately
missing values, a zero total, a PDF with its total on the second page, and a
six-page PDF that must be rejected. To include two printed Bangla and bilingual
cases, add `--bangla-font /path/to/font.ttf` using a Bangla font and Pillow built
with libraqm. The fixtures and ground truth live in
[`invoice_fixtures.py`](invoice_fixtures.py).

The report counts wrong, missing, and unexpected values separately. Failed
requests stay visible in the field totals and latency summary. The PDF cases
also check page counts and the page identified as the source of the total.
Exit status 1 means at least one case differed from its expected result.
Use the same fixtures, font, and cache settings when comparing runs.
The report measures API behavior and latency on synthetic invoices. Time the
operator's review and CSV export separately.

## Text-only extraction eval

The original `run_eval` takes prepared OCR text and scores the configured LLM
without sending files through the HTTP API.

### What it measures

For each labeled document it compares the model's extraction against the
ground-truth JSON, field by field, and reports:

- **Field accuracy** — fraction of ground-truth fields extracted correctly
- **Precision** — of the values the model produced, how many were right
- **Recall** — of the values that should have been found, how many were
- **Hallucination rate** — values the model invented that aren't in the document

Hallucination rate is the one that matters most: a model that confidently
fills in a `total` that isn't on the page is worse than one that returns null.

### Running it locally

The harness uses whatever provider is configured (see the root `.env.example`).
The zero-cost path is a local Ollama model:

```bash
# 1. Install Ollama (https://ollama.com) and pull a model
ollama pull llama3.1

# 2. Point the app at it (these are the defaults already)
export LLM_PROVIDER=openai_compatible
export LLM_BASE_URL=http://localhost:11434/v1
export LLM_MODEL=llama3.1

# 3. Run the evals
python -m evals.run_eval
```

To compare against a hosted model, change the provider and re-run — the
scorecard is directly comparable:

```bash
export LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=sk-... ANTHROPIC_MODEL=claude-opus-4-8
python -m evals.run_eval
```

### Dataset format

Each file in `dataset/` is one labeled example:

```json
{
  "schema": "invoice",
  "text": "...OCR text of the document...",
  "expected": { "vendor_name": "...", "total": 123.45, ... }
}
```

Create hand-labeled JSON cases in `dataset/` for this legacy runner. Use
`run_invoice_eval` for generated fixtures that are available in a clean checkout.
