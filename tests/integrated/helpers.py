from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings

PASSWORD = "password123"
FIXED_OTP = "123456"
FORBIDDEN_DETAIL = "Insufficient workspace permissions"
INVALID_DETAIL = "Could not validate credentials"
_REFRESH_COOKIE = settings.refresh_token_cookie_name
_DEVICE_COOKIE = settings.device_id_cookie_name


def start_register(
    client: TestClient,
    email: str = "alice@example.com",
    password: str = PASSWORD,
) -> dict:
    """POST /auth/register -> 202 OperationResponse pending (OTP generation patched)."""
    with (
        patch("app.users.service.generate_registration_otp", return_value=FIXED_OTP),
        patch(
            "app.users.jobs.send_registration_otp_email",
            return_value="Your Taskman verification code",
        ),
    ):
        response = client.post(
            "/auth/register",
            json={"email": email, "password": password},
        )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["status"] == "pending"
    assert isinstance(body.get("message"), str) and body["message"]
    assert body.get("data") and "registration_id" in body["data"]
    return body


def verify_register(
    client: TestClient,
    registration_id: str,
    otp: str = FIXED_OTP,
) -> dict:
    """POST /auth/register/verify -> 201 OperationResponse completed (welcome mail patched)."""
    with patch(
        "app.users.jobs.send_welcome_email",
        return_value="Welcome to Taskman",
    ):
        response = client.post(
            "/auth/register/verify",
            json={"registration_id": registration_id, "otp": otp},
        )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "completed"
    assert isinstance(body.get("message"), str) and body["message"]
    assert body.get("data") and "id" in body["data"] and "email" in body["data"]
    return body


def register(client: TestClient, email: str = "alice@example.com") -> dict:
    """Full OTP registration; returns UserRead fields from OperationResponse.data."""
    pending = start_register(client, email=email)
    verified = verify_register(client, pending["data"]["registration_id"])
    return verified["data"]


def login(client: TestClient, email: str = "alice@example.com") -> dict[str, str]:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def create_workspace(
    client: TestClient,
    headers: dict[str, str],
    name: str = "Engineering",
) -> dict:
    response = client.post(
        "/workspaces",
        json={"name": name},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def tasks_url(workspace_id: str, task_id: str | None = None) -> str:
    base = f"/workspaces/{workspace_id}/tasks"
    return f"{base}/{task_id}" if task_id else base


def post_tasks(
    client: TestClient,
    workspace_id: str,
    headers: dict[str, str],
    items: list[dict],
):
    """POST collection create with a JSON array of task bodies."""
    return client.post(tasks_url(workspace_id), json=items, headers=headers)


def delete_tasks(
    client: TestClient,
    workspace_id: str,
    headers: dict[str, str],
    task_ids: list[str],
):
    """DELETE collection with a JSON array of task ids."""
    return client.request(
        "DELETE",
        tasks_url(workspace_id),
        json=task_ids,
        headers=headers,
    )


def _httponly_cookie_value(response, cookie_name: str) -> str:
    """Assert Set-Cookie for cookie_name is present and HttpOnly; return its value."""
    prefix = f"{cookie_name}="
    headers = response.headers.get_list("set-cookie")
    matches = [h for h in headers if h.startswith(prefix)]
    assert matches, f"missing Set-Cookie for {cookie_name}: {headers}"
    header = matches[0]
    assert "HttpOnly" in header or "httponly" in header.lower(), header
    value = header.split(";", 1)[0].removeprefix(prefix)
    assert value, header
    return value


def assert_httponly_refresh_cookie(response) -> str:
    return _httponly_cookie_value(response, _REFRESH_COOKIE)


def assert_httponly_device_cookie(response) -> str:
    return _httponly_cookie_value(response, _DEVICE_COOKIE)


def clear_device_cookie(client: TestClient) -> None:
    """Drop device_id so the next login mints a new install identity."""
    client.cookies.delete(_DEVICE_COOKIE)


def login_tokens(client: TestClient, email: str = "alice@example.com") -> dict:
    response = client.post(
        "/auth/login",
        json={"email": email, "password": PASSWORD},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert "refresh_token" not in body
    refresh_token = assert_httponly_refresh_cookie(response)
    device_id = assert_httponly_device_cookie(response)
    # Keep jar in sync for the next request (TestClient + HttpOnly can be flaky).
    client.cookies.set(_REFRESH_COOKIE, refresh_token)
    client.cookies.set(_DEVICE_COOKIE, device_id)
    return {
        "access_token": body["access_token"],
        "token_type": body["token_type"],
        "refresh_token": refresh_token,
        "device_id": device_id,
    }


def _use_refresh_cookie(client: TestClient, refresh_token: str | None) -> None:
    """Point the client jar at a specific refresh cookie (or leave jar as-is)."""
    if refresh_token is not None:
        client.cookies.set(_REFRESH_COOKIE, refresh_token)


def refresh(client: TestClient, refresh_token: str | None = None):
    _use_refresh_cookie(client, refresh_token)
    return client.post("/auth/refresh")


def logout(client: TestClient, refresh_token: str | None = None):
    _use_refresh_cookie(client, refresh_token)
    return client.post("/auth/logout")


def logout_all(client: TestClient, refresh_token: str | None = None):
    _use_refresh_cookie(client, refresh_token)
    return client.delete("/auth/sessions")


def _refresh_with_only(client: TestClient, refresh_token: str):
    """Refresh using exactly one cookie value (no jar duplicates)."""
    client.cookies.clear()
    client.cookies.set(_REFRESH_COOKIE, refresh_token)
    return client.post("/auth/refresh")


def _logout_all_with_only(client: TestClient, refresh_token: str):
    """Logout-all using exactly one cookie value (no jar duplicates)."""
    client.cookies.clear()
    client.cookies.set(_REFRESH_COOKIE, refresh_token)
    return client.delete("/auth/sessions")


def list_sessions(client: TestClient, access_token: str):
    return client.get("/auth/sessions", headers=auth_header(access_token))


def delete_session(client: TestClient, access_token: str, session_id: str):
    return client.delete(
        f"/auth/sessions/{session_id}", headers=auth_header(access_token)
    )


def auth_header(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


def assert_unauthorized(response) -> None:
    assert response.status_code == 401, response.text
    assert response.json()["detail"] == INVALID_DETAIL
    assert response.headers.get("www-authenticate") == "Bearer"
