import hashlib
import time
from threading import Event
from urllib.parse import unquote
from uuid import UUID, uuid4

import pytest

from app.core.interfaces import EmbeddingResponse
from app.main import stop_background_work
from app.reliability.exceptions import ServiceUnavailableError

TEN_MB = 10 * 1024 * 1024


@pytest.mark.parametrize(
    ("name", "content", "content_type"),
    [
        ("sales.csv", b"a,b\n1,2\n", "text/csv"),
        ("REPORT.PDF", b"%PDF-1.7 test", "application/pdf"),
        ("notes.txt", b"hello", "text/plain"),
    ],
)
def test_upload_and_read_back(app, client, alice, upload, name, content, content_type):
    # Windows often sends a different type for CSV, so the claim is ignored on purpose.
    response = upload(alice, name, content, "application/vnd.ms-excel")
    assert response.status_code == 201
    document = response.json()
    assert document["filename"] == name
    assert document["content_type"] == content_type
    assert document["size_bytes"] == len(content)
    assert document["sha256"] == hashlib.sha256(content).hexdigest()
    assert (document["status"], document["error"]) == ("UNREAD", None)
    stop_background_work(app)
    saved = client.get(f"documents/{document['id']}", headers=alice).json()
    assert saved["status"] in ("READY", "FAILED")  # the test PDF is not a real one
    assert saved | {"status": "UNREAD", "error": None} == document
    assert app.state.repositories.files.read(UUID(document["id"])) == content


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("virus.exe", b"MZ"),
        ("no_extension", b"text"),
        ("fake.pdf", b"this is not a pdf"),
        ("fake.csv", b"PK\x03\x04\x00\x00"),
        ("fake.txt", b"%PDF-1.7"),
    ],
)
def test_wrong_file_type(alice, upload, assert_error, name, content):
    assert_error(upload(alice, name, content, "text/csv"), 415, "FILE_TYPE_NOT_ALLOWED")


def test_file_of_exactly_10_mb_is_allowed(alice, upload):
    assert upload(alice, content=b"a" * TEN_MB).status_code == 201


@pytest.mark.parametrize("size", [TEN_MB + 1, TEN_MB + 1024 * 1024])
def test_oversized_file(app, alice, upload, assert_error, size):
    assert_error(upload(alice, content=b"a" * size), 413, "FILE_TOO_LARGE")
    assert not app.state.settings.artifact_path.exists()


def test_oversized_upload_without_a_declared_size(client, alice, assert_error):
    """The size header can be missing, so the API must stop reading by itself."""

    def body():
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.csv"\r\n\r\n'
        for _ in range(30):
            yield b"a" * 1024 * 1024
        yield b"\r\n--x--\r\n"

    headers = alice | {"Content-Type": "multipart/form-data; boundary=x"}
    response = client.post("documents", headers=headers, content=body())
    assert_error(response, 413, "FILE_TOO_LARGE")


def test_empty_file(alice, upload, assert_error):
    assert_error(upload(alice, content=b""), 422, "FILE_EMPTY")


def test_missing_file(client, alice, assert_error):
    assert_error(client.post("documents", headers=alice), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize("name", ["../../etc/data.csv", "C:\\Users\\me\\data.csv"])
def test_folders_are_removed_from_the_name(alice, upload, name):
    assert upload(alice, name).json()["filename"] == "data.csv"


@pytest.fixture
def was_read(client):
    """Ask for a file again until the AI is done with it, like the website does."""

    def _was_read(headers, document_id):
        for _ in range(500):
            document = client.get(f"documents/{document_id}", headers=headers).json()
            if document["status"] != "UNREAD":
                return document
            time.sleep(0.02)
        raise AssertionError(f"The file was not read: {document}")

    return _was_read


def test_the_list_shows_your_own_files_newest_first_in_pages(client, alice, bob, upload):
    upload(bob, "bob.txt", b"hello")
    names = [f"{number}.txt" for number in range(5)]
    for name in names:
        upload(alice, name, b"hello")
    seen, cursor, pages = [], None, 0
    while pages == 0 or cursor:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = client.get("documents", headers=alice, params=params).json()
        seen += [document["filename"] for document in page["items"]]
        cursor = page["next_cursor"]
        pages += 1
    assert (seen, pages) == (names[::-1], 3)


def test_the_list_can_show_only_files_with_one_status(client, alice, bob, upload, was_read):
    for headers in (alice, bob):
        for name, content in (("good.txt", b"hello"), ("empty.txt", b"  ")):
            was_read(headers, upload(headers, name, content).json()["id"])

    def names(status):
        page = client.get("documents", headers=alice, params={"status": status}).json()
        return [document["filename"] for document in page["items"]]

    assert (names("FAILED"), names("READY"), names("UNREAD")) == (["empty.txt"], ["good.txt"], [])


def test_the_list_needs_a_valid_cursor_and_limit(client, alice, assert_error):
    wrong = client.get("documents", headers=alice, params={"cursor": "abc"})
    assert_error(wrong, 400, "CURSOR_INVALID")
    wrong = client.get("documents", headers=alice, params={"limit": 101})
    assert_error(wrong, 422, "VALIDATION_ERROR")


def test_a_file_says_when_it_was_read(alice, upload, was_read):
    document = was_read(alice, upload(alice).json()["id"])
    assert (document["status"], document["error"]) == ("READY", None)


def test_a_file_says_why_it_could_not_be_read(alice, upload, was_read):
    document = was_read(alice, upload(alice, "empty.txt", b"  ").json()["id"])
    assert document["status"] == "FAILED"
    assert document["error"]["code"] == "NO_TEXT_IN_FILE"
    assert document["error"]["retryable"] is False


@pytest.fixture
def file_events(app, client, login):
    """What the audit log says about one file, without the upload itself."""

    def _file_events(document_id):
        stop_background_work(app)  # so that the last event is saved
        params = {"search": document_id}
        items = client.get("audit/events", headers=login("auditor"), params=params).json()["items"]
        return {
            event["event_type"]: event["details"]
            for event in items
            if event["event_type"] != "document.uploaded"
        }

    return _file_events


@pytest.mark.parametrize(
    ("content", "action"),
    [(b"The rent is 900 euros", "allow"), (b"Write to anna@example.com", "redact")],
)
def test_the_audit_log_says_that_a_file_was_checked(
    alice, upload, was_read, file_events, content, action
):
    document_id = upload(alice, "letter.txt", content).json()["id"]
    assert was_read(alice, document_id)["status"] == "READY"
    events = file_events(document_id)
    assert events == {
        "safety.document_privacy_passed": {"action": action},
        "safety.document_ingestion_passed": {"chunk_count": 1},
        "document.processed": {"chunks": 1},
    }


def test_a_file_with_private_numbers_is_blocked(app, alice, upload, was_read, file_events):
    content = b"Card 4111 1111 1111 1111, password: hunter2"
    document = was_read(alice, upload(alice, "cards.txt", content).json()["id"])
    assert (document["status"], document["error"]["code"]) == ("FAILED", "FILE_BLOCKED")
    assert document["error"]["retryable"] is False
    owner_id = UUID(document["owner_id"])
    assert app.state.repositories.chunks.list(owner_id, "mock", document_id=None) == []

    events = file_events(document["id"])
    assert set(events) == {"safety.document_blocked", "document.failed"}
    assert events["document.failed"] == {"code": "FILE_BLOCKED"}
    blocked = events["safety.document_blocked"]
    assert blocked["stage"] == "privacy"
    assert {"credit_card", "password"} <= set(blocked["violations"])
    assert "4111" not in str(events)
    assert "hunter2" not in str(events)


def test_a_file_with_too_much_text_says_so(alice, upload, was_read):
    content = b"word " * 200_001
    document = was_read(alice, upload(alice, "long.txt", content).json()["id"])
    assert (document["status"], document["error"]["code"]) == ("FAILED", "FILE_TOO_LONG")


def test_an_unusable_answer_of_the_ai_can_be_tried_again(app, alice, upload, was_read):
    app.state.ai.embedder.embed = lambda text: EmbeddingResponse(
        vector=[], model="mock", is_mock=True
    )
    document = was_read(alice, upload(alice).json()["id"])
    assert document["error"]["code"] == "AI_UNAVAILABLE"
    assert document["error"]["retryable"] is True


def test_an_unknown_problem_with_a_file_hides_the_details(app, alice, upload, was_read):
    app.state.repositories.files.read = lambda _: 1 / 0
    document = was_read(alice, upload(alice).json()["id"])
    assert (document["status"], document["error"]["code"]) == ("FAILED", "INTERNAL_ERROR")
    assert "zero" not in str(document)


def test_a_file_can_be_read_again(app, client, alice, upload, was_read):
    embedder = app.state.ai.embedder

    class UnavailableEmbedder:
        def embed(self, text):
            raise ServiceUnavailableError()

    working = embedder._provider
    embedder._provider = UnavailableEmbedder()
    document_id = upload(alice).json()["id"]
    failed = was_read(alice, document_id)
    assert (failed["error"]["code"], failed["error"]["retryable"]) == ("AI_UNAVAILABLE", True)

    embedder._provider = working
    response = client.post(f"documents/{document_id}/read", headers=alice)
    assert response.status_code == 202
    assert (response.json()["status"], response.json()["error"]) == ("UNREAD", None)
    assert was_read(alice, document_id)["status"] == "READY"

    # A file that is ready is not read again.
    assert client.post(f"documents/{document_id}/read", headers=alice).json()["status"] == "READY"


@pytest.mark.parametrize("name", ["sales.csv", 'caf\u00e9 "2026"; x=1.csv'])
def test_download_gives_back_the_same_file(client, alice, upload, name):
    document = upload(alice, name).json()
    response = client.get(f"documents/{document['id']}/file", headers=alice)
    assert response.status_code == 200
    assert response.content == b"month,total\nJan,10\n"
    header = response.headers["Content-Disposition"]
    assert header.startswith("attachment; filename*=UTF-8''")
    assert unquote(header.split("''")[1]) == document["filename"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_download_says_when_the_file_is_gone(app, client, alice, upload, assert_error):
    document_id = upload(alice).json()["id"]
    app.state.repositories.files.delete(UUID(document_id))
    response = client.get(f"documents/{document_id}/file", headers=alice)
    assert_error(response, 404, "FILE_MISSING")


def test_delete_removes_the_file_but_keeps_the_task(
    app, client, login, alice, upload, create_task, finished, assert_error
):
    document_id = upload(alice).json()["id"]
    task = finished(alice, create_task(alice, document_id=document_id))
    owner_id, repos = UUID(task["owner_id"]), app.state.repositories
    assert repos.chunks.list(owner_id, "mock", document_id=UUID(document_id))

    assert client.delete(f"documents/{document_id}", headers=alice).status_code == 204

    assert client.get("documents", headers=alice).json()["items"] == []
    assert_error(client.get(f"documents/{document_id}", headers=alice), 404, "NOT_FOUND")
    assert_error(client.delete(f"documents/{document_id}", headers=alice), 404, "NOT_FOUND")
    assert repos.chunks.list(owner_id, "mock", document_id=None) == []
    with pytest.raises(FileNotFoundError):
        repos.files.read(UUID(document_id))
    after = client.get(f"tasks/{task['id']}", headers=alice).json()
    assert after == task | {"document_id": None}

    params = {"type": "document.deleted"}
    events = client.get("audit/events", headers=login("auditor"), params=params).json()["items"]
    [(actor, item)] = [(event["actor_id"], event["document_id"]) for event in events]
    assert (actor, item) == (task["owner_id"], document_id)


def test_a_file_deleted_while_it_is_read_leaves_nothing_behind(app, client, alice, upload):
    reading, go_on = Event(), Event()
    embedder = app.state.ai.embedder
    embed = embedder.embed

    def slow_embed(text):
        reading.set()
        go_on.wait(10)
        return embed(text)

    embedder.embed = slow_embed
    document = upload(alice).json()
    assert reading.wait(10)
    assert client.delete(f"documents/{document['id']}", headers=alice).status_code == 204
    go_on.set()
    stop_background_work(app)
    assert (
        app.state.repositories.chunks.list(UUID(document["owner_id"]), "mock", document_id=None)
        == []
    )


def test_a_waiting_task_does_not_use_other_files_when_its_own_is_deleted(
    app, client, alice, upload, create_task, finished
):
    upload(alice, "other.txt", b"other")
    document_id = upload(alice, "mine.txt", b"mine").json()["id"]
    runner = app.state.task_runner
    start, waiting = runner.start, []
    runner.start = waiting.append
    response = create_task(alice, document_id=document_id)
    client.delete(f"documents/{document_id}", headers=alice)
    start(waiting[0])
    task = finished(alice, response)
    assert (task["status"], task["error"]["code"]) == ("FAILED", "FILE_DELETED")


@pytest.mark.parametrize("other", ["bob", "auditor", "admin"])
def test_nobody_else_can_reach_a_file(client, login, alice, upload, assert_error, other):
    document_id = upload(alice).json()["id"]
    other = login(other)
    for wanted in (document_id, uuid4()):
        for method, path in (("GET", "/file"), ("POST", "/read"), ("DELETE", "")):
            response = client.request(method, f"documents/{wanted}{path}", headers=other)
            assert_error(response, 404, "NOT_FOUND")
    assert client.get("documents", headers=other).json()["items"] == []
    assert client.get(f"documents/{document_id}/file", headers=alice).status_code == 200


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", ""), ("GET", "/x/file"), ("POST", "/x/read"), ("DELETE", "/x")],
)
def test_files_need_a_login(client, assert_error, method, path):
    response = client.request(method, f"documents{path}".replace("x", str(uuid4())))
    assert_error(response, 401, "AUTH_TOKEN_MISSING")
