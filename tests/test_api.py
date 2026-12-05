import importlib

from fastapi.testclient import TestClient


def test_upload_ask_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("CYBERMIND_DATA", str(tmp_path))
    import cybermind.config, cybermind.app
    importlib.reload(cybermind.config)
    app = importlib.reload(cybermind.app)
    c = TestClient(app.app)

    assert c.get("/").status_code == 200
    r = c.post("/api/upload", files={"file": ("note.md", b"# Note\n\nThe backup server is bk-07 in rack 4.")})
    assert r.status_code == 200, r.text
    doc = r.json()["doc_id"]
    assert c.post("/api/upload", files={"file": ("evil.exe", b"MZ")}).status_code == 415

    body = c.post("/api/ask", json={"q": "Which rack is the backup server in?"}).text
    assert "event: sources" in body and "event: done" in body and "rack 4" in body

    assert c.delete(f"/api/docs/{doc}").status_code == 200
    assert c.get("/api/docs").json() == []
    app.engine.store.close()


def test_demo_mode_protects_samples_and_caps_uploads(tmp_path, monkeypatch):
    seed = tmp_path / "seed"; seed.mkdir()
    (seed / "a.md").write_text("# A\n\n" + "Alpha report body with enough words to chunk. " * 5)
    monkeypatch.setenv("CYBERMIND_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("DEMO", "1"); monkeypatch.setenv("SEED_DIRS", str(seed)); monkeypatch.setenv("DEMO_MAX_UPLOADS", "2")
    import cybermind.config, cybermind.app
    importlib.reload(cybermind.config)
    app = importlib.reload(cybermind.app)
    c = TestClient(app.app)
    docs = c.get("/api/docs").json()
    assert len(docs) == 1 and docs[0]["locked"]
    assert c.delete(f"/api/docs/{docs[0]['doc_id']}").status_code == 403
    for i in range(3):
        assert c.post("/api/upload", files={"file": (f"u{i}.md", (f"# U{i}\n\n" + f"upload number {i} has some text in it. " * 5).encode())}).status_code == 200
    titles = sorted(d["title"] for d in c.get("/api/docs").json())
    assert titles == ["A", "U1", "U2"]          # oldest visitor upload evicted, sample kept
    app.engine.store.close()
