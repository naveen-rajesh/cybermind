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
