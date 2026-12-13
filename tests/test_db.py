from hakeem.db import Database


def test_sessions_messages_and_document_search(tmp_path):
    db = Database(str(tmp_path / "hakeem.sqlite3"))
    db.initialize()

    session_id = db.create_session()
    db.add_message(session_id, "user", "What is hypertension?")
    db.add_message(session_id, "assistant", "It is persistently elevated blood pressure.")

    messages = db.get_messages(session_id)
    assert [message["role"] for message in messages] == ["user", "assistant"]

    document_id = db.add_document(
        "Blood pressure guide",
        "local-guide.md",
        "Hypertension is another term for persistently elevated blood pressure.",
    )
    results = db.search_documents("hypertension blood pressure")
    assert results
    assert results[0]["document_id"] == document_id
    assert db.delete_document(document_id)
    assert db.search_documents("hypertension blood pressure") == []
