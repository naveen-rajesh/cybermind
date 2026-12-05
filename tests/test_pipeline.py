from dataclasses import replace
from pathlib import Path

import pytest

from cybermind.config import settings
from cybermind.ingest import chunk_document
from cybermind.llm import Extractive
from cybermind.prompts import REFUSAL
from cybermind.rag import Engine
from cybermind.store import tokens

SAMPLES = Path(__file__).parent.parent / "samples"


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    cfg = replace(settings, embedder="hash", data_dir=tmp_path_factory.mktemp("data"))
    eng = Engine(cfg, backend=Extractive())
    for f in sorted(SAMPLES.glob("*.md")):
        eng.ingest(f.name, f.read_bytes())
    yield eng
    eng.store.close()


def test_tokenizer_keeps_security_identifiers():
    t = tokens("Patched CVE-2024-3400 on 203.0.113.45, see T1566.001")
    assert "cve-2024-3400" in t and "203.0.113.45" in t and "t1566.001" in t


def test_chunks_keep_headings_and_overlap():
    text = "# Report\n\n## Timeline\n\n" + " ".join(f"w{i}" for i in range(500))
    _, title, chunks = chunk_document("r.md", text.encode(), 220, 40)
    assert title == "Report"
    assert len(chunks) >= 3
    assert all("Timeline" in c.heading for c in chunks)
    first, second = chunks[0].text.split(), chunks[1].text.split()
    assert first[-40:] == second[:40]


def test_reingesting_replaces_not_duplicates(engine):
    before = engine.store.count()
    f = next(SAMPLES.glob("*.md"))
    engine.ingest(f.name, f.read_bytes())
    assert engine.store.count() == before


def test_rejects_unknown_types(engine):
    with pytest.raises(ValueError):
        engine.ingest("x.exe", b"MZ")


def test_retrieves_exact_identifier(engine):
    hits = engine.retrieve("Which ShareVault version fixes CVE-2026-11873?")
    assert "7.4.3" in hits[0].payload["text"] or "7.4.3" in hits[1].payload["text"]


def test_answer_is_cited_and_grounded(engine):
    out = engine.answer("Which IP address was the data exfiltrated to?")
    assert "[" in out["answer"]
    assert out["grounding"]["score"] >= 0.8


def test_off_topic_is_refused(engine):
    out = engine.answer("Who won the 2022 FIFA World Cup?")
    assert REFUSAL in out["answer"]
    assert out["grounding"]["refused"]


def test_grounding_flags_invented_identifier(engine):
    from cybermind.grounding import check
    hits = engine.retrieve("How did attackers get in to Northwind?")
    g = check("The attackers exploited CVE-2023-9999 on the VPN [1].", hits, engine.embedder)
    assert g["sentences"][0]["label"] == "unsupported"
    assert "cve-2023-9999" in [m.lower() for m in g["sentences"][0]["missing_ids"]]


def test_bad_citation_number_is_unsupported(engine):
    from cybermind.grounding import check
    hits = engine.retrieve("Where was the stolen data sent?")
    g = check("Data went to 203.0.113.45 [42].", hits, engine.embedder)
    assert g["sentences"][0]["label"] == "unsupported"


def test_pdf_heading_guess_ignores_wrapped_body_lines():
    from cybermind.ingest import looks_like_heading
    assert looks_like_heading("3. Timeline")
    assert looks_like_heading("Indicators of Compromise")
    assert looks_like_heading("Root Cause")
    assert not looks_like_heading("The attackers then moved to the file server and")
    assert not looks_like_heading("Jenkins was reachable from the internet because")
    assert not looks_like_heading("14 Aug 02:13")
    assert not looks_like_heading("19 to 21 Aug")


def test_pdf_subheadings_keep_their_numbered_section():
    from cybermind.ingest import sections
    secs = sections([("3. Timeline\nTime (UTC) Event\n14 Aug 02:13\nfirst exploitation\n4. Root Cause\nthe firewall rule", 1)], markdown=False)
    assert secs[0].heading == ["3. Timeline", "Time (UTC) Event"]
    assert secs[-1].heading == ["4. Root Cause"]


def test_typographic_hyphens_are_normalised():
    from cybermind.rag import PLAIN
    assert "ci\u2011artifact\u2011uploader, 14\u201322 Aug".translate(PLAIN) == "ci-artifact-uploader, 14-22 Aug"
