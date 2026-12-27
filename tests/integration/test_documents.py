import hashlib
from uuid import UUID

import pytest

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
    assert client.get(f"documents/{document['id']}", headers=alice).json() == document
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
