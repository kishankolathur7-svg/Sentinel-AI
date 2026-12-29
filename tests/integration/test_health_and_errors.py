def test_health_needs_no_login(client, database_url):
    response = client.get("health")
    assert response.status_code == 200
    storage = "postgres" if database_url else "memory"
    assert response.json() == {
        "status": "ok",
        "storage": storage,
        "dev_login_enabled": True,
        "auth": None,
    }


def test_health_tells_the_website_where_people_log_in(app, client):
    app.state.settings.auth_public_key = "sb_publishable_test"
    assert client.get("health").json()["auth"] == {
        "url": "https://auth.test",
        "public_key": "sb_publishable_test",
    }


def test_unknown_url_uses_the_error_format(client, assert_error):
    assert_error(client.get("nothing-here"), 404, "NOT_FOUND")


def test_wrong_method_uses_the_error_format(client, assert_error):
    assert_error(client.delete("health"), 405, "METHOD_NOT_ALLOWED")


def test_validation_error_does_not_repeat_user_input(client, alice, assert_error):
    response = client.get("tasks/my-private-text", headers=alice)
    assert_error(response, 422, "VALIDATION_ERROR")
    assert "my-private-text" not in response.text


def test_crash_uses_the_error_format_and_hides_details(app, client, assert_error):
    @app.get("/api/v1/crash")
    def crash():
        raise RuntimeError("secret database detail")

    response = client.get("crash")
    assert_error(response, 500, "INTERNAL_ERROR")
    assert "secret" not in response.text


def test_docs_open(client):
    assert client.get("http://test/docs").status_code == 200
    paths = client.get("http://test/openapi.json").json()["paths"]
    assert {"/api/v1/health", "/api/v1/documents", "/api/v1/tasks"} <= set(paths)


def test_any_huge_request_is_stopped_early(client, alice, assert_error):
    """No route checks this size, so only the middleware can refuse it."""
    headers = alice | {"Idempotency-Key": "k", "Content-Type": "application/json"}
    chunks = (b" " * 1024 * 1024 for _ in range(12))
    assert_error(client.post("tasks", headers=headers, content=chunks), 413, "FILE_TOO_LARGE")
