import httpx
import pytest

from ..api.auth_api import AuthApi
from ..api.resume_api import ResumeApi
from ..config.settings import load_settings
from ..core.assertions import result
from ..core.base_client import BaseClient
from ..core.exceptions import ApiRequestError


def test_environment_override(monkeypatch):
  monkeypatch.setenv("QA_BASE_URL", "http://example.test/")
  assert load_settings("dev").base_url == "http://example.test"
  assert load_settings("test").log_level == "INFO"
  with pytest.raises(ValueError):
    load_settings("unknown")


def test_cookie_and_csrf(settings, caplog):
  def handler(request):
    path = request.url.path
    if path == "/api/auth/login":
      return httpx.Response(200, json={"code": 200}, headers={"Set-Cookie": "sid=abc; Path=/"})
    assert request.headers["cookie"] == "sid=abc"
    if path == "/api/auth/csrf":
      data = {"headerName": "X-CSRF", "token": "private-token"}
      return httpx.Response(200, json={"code": 200, "data": data})
    assert path in ("/api/resumes/upload", "/api/resumes/123")
    code = 200 if request.headers.get("X-CSRF") == "private-token" else 403
    return httpx.Response(200, json={"code": code})

  client = BaseClient(settings, transport=httpx.MockTransport(handler))
  try:
    result(AuthApi(client).login("demo", "private-password"))
    api = ResumeApi(client)
    files = {"file": ("test.pdf", b"private-content", "application/pdf")}
    result(api.upload_resume(files, with_csrf=False), 403)
    result(api.upload_resume(files))
    result(api.delete_resume(123))
    assert "code=403" in caplog.text
    assert "private-" not in caplog.text
    assert "sid=abc" not in caplog.text
  finally:
    client.close()


def test_timeout_no_retry(settings, caplog):
  attempts = []

  def handler(request):
    attempts.append(request.method)
    raise httpx.ReadTimeout("private-value", request=request)

  client = BaseClient(settings, transport=httpx.MockTransport(handler))
  try:
    with pytest.raises(ApiRequestError, match="POST /example ReadTimeout") as error:
      client.post("/example?token=private-token")
    assert attempts == ["POST"]
    assert "private-" not in str(error.value) + caplog.text
  finally:
    client.close()
