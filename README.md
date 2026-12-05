# Cybermind

**Live demo:** https://cybermind-f5b5.onrender.com (free instance: the first load after it's been idle takes about a minute)

Ask questions about your own security documents — incident reports, threat briefs, vendor advisories, runbooks — and get short answers where every sentence points back to the passage it came from. If the documents don't say it, it tells you so instead of guessing.

I built this because skimming a 30-page IR report to find "which account did they pivot with" is slow, and general chatbots will happily invent a CVE number that looks right. In security work a wrong identifier is worse than no answer.

## What it does

- **Upload** PDF, Markdown, text or HTML. Files are split by heading into ~220-word chunks with overlap, so a chunk keeps its section name ("Root cause", "Indicators").
- **Hybrid retrieval.** Each question is searched two ways and the results are merged with reciprocal rank fusion:
  - vector search (BGE-small embeddings in Qdrant) for meaning — "how did they get in" finds "initial access";
  - BM25 keyword search with a tokenizer that keeps `CVE-2024-3400`, `203.0.113.45`, `T1566.001` and hashes as single tokens. Plain embeddings are bad at exact identifiers, which is most of what analysts look up.
- **Cited answers.** The model gets the top 6 passages numbered `[1]..[6]` and has to cite them. Off-topic questions get "The uploaded documents don't cover this."
- **Grounding check.** After the answer is written, every sentence is checked against the passages it cites — no second LLM call, just:
  - any CVE / IP / hash / technique ID in the sentence must appear in the cited source (hard fail otherwise),
  - embedding similarity + word overlap with the best source sentence.

  Sentences are marked supported / weak / unsupported in the UI, and you get an overall score.
- **UI.** A particle sphere sits around the answer. Move the cursor through it and the particles burn off like ash and drift back. It swirls while it's thinking. Click a citation to see the exact passage, with its vector and keyword rank.

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
ollama pull llama3.2          # local model, nothing leaves the machine
uvicorn cybermind.app:app --reload
```

Open http://localhost:8000 and drop the files from `samples/` onto the page (they're fictional reports written for testing).

No Ollama? Set `LLM=openai` with `OPENAI_API_KEY` (defaults to Groq's OpenAI-compatible endpoint, `OPENAI_BASE` to change it). With no model at all it falls back to quoting the best source sentences, so it still works, just less fluently.

| env var | default | |
|---|---|---|
| `LLM` | `ollama` | `ollama`, `openai` or `extractive` |
| `OLLAMA_MODEL` | `llama3.2` | |
| `EMBEDDER` | `fastembed` | `hash` = tiny offline embedder, used in tests |
| `CYBERMIND_DATA` | `data/` | where Qdrant and the chunk index live |

## Deploy

`render.yaml` deploys the public demo on Render's free plan. The writing model runs on Groq (set `OPENAI_API_KEY` in the Render dashboard); retrieval, citations and the grounding check run on the server. With `DEMO=1` it preloads `samples/` and `test-report/`, keeps those from being deleted, caps visitor uploads at 8 (oldest dropped) and rate-limits questions per IP. The free instance sleeps when idle, so the first request after a while takes about a minute.

## Evaluate

```bash
python -m cybermind.evaluate
```

This runs 16 labelled questions over `samples/`. 14 are answerable and 2 should be refused. It reports hit@6, MRR, answer hit rate, mean groundedness and refusal accuracy. Point `--docs` and `--set` at your own files to test on real reports.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

These run offline with the hash embedder and the extractive backend.

## Layout

```
cybermind/
  ingest.py     parse + heading-aware chunking
  embed.py      fastembed (BGE-small) / hash fallback
  store.py      Qdrant + BM25 + rank fusion
  prompts.py    system prompt, citation format
  llm.py        Ollama, OpenAI-compatible, extractive
  grounding.py  per-sentence support check
  rag.py        pipeline
  app.py        FastAPI, SSE streaming
  evaluate.py   eval CLI
  static/       the UI (one file, canvas particles)
```

## Limits

- Scanned PDFs need OCR first; it only reads embedded text.
- The grounding check catches invented identifiers and unsupported sentences well, but it can't catch a claim that reuses the source's words to say something the source doesn't.
- Single user, local. There's no auth on the upload endpoint, so don't expose it publicly as-is.
