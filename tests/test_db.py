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


def test_session_ownership_and_device_tool_permissions(tmp_path):
    db = Database(str(tmp_path / "ownership.sqlite3"))
    db.initialize()
    session = db.create_session(owner_id="alice", device_id="phone-a")
    assert db.session_exists(session, "alice")
    assert not db.session_exists(session, "bob")
    assert not db.delete_session(session, "bob")
    assert db.delete_session(session, "alice")

    db.register_device("alice", "phone-a", ["gps"])
    db.replace_device_tools("alice", "phone-a", [{
        "name": "get_location",
        "description": "Return the device location",
        "input_schema": {"type": "object", "properties": {}},
    }])
    tools = db.get_device_tools("alice", "phone-a", enabled_only=False)
    assert len(tools) == 1 and tools[0]["enabled"] is False
    assert db.get_device_tools("alice", "phone-a") == []
    assert db.set_device_tool_permission("alice", "phone-a", "get_location", True)
    assert db.get_device_tools("alice", "phone-a")[0]["name"] == "get_location"
