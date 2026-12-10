from __future__ import annotations

from tgbot.services.rag import chunk_text, extract_text


def test_chunk_text_respects_size_and_overlap():
    text = "\n".join(f"line {index} " + "x" * 80 for index in range(40))
    chunks = chunk_text(text, size=500, overlap=50)
    assert chunks
    assert all(len(chunk) <= 500 for chunk in chunks)
    assert sum(len(chunk) for chunk in chunks) >= len(text) - 100


def test_extract_text_plain_and_unknown():
    assert extract_text("faq.txt", "Привет".encode()) == "Привет"
    assert "fallback" in extract_text("file.unknown", b"fallback")
