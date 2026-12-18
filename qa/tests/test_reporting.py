import httpx
import pytest

from ..core.assertions import result
from ..core.base_client import BaseClient
from ..core.reporting import safe_route


def test_safe_route():
  assert safe_route("/api/resumes/123/detail?q=demo") == "/api/resumes/{id}/detail"


def test_business_failure(settings, caplog):
  def handler(request):
    return httpx.Response(200, json={"code": 400, "data": "SYNTHETIC_PRIVATE_BODY"})

  client = BaseClient(settings, transport=httpx.MockTransport(handler))
  try:
    response = client.post("/demo?key=SYNTHETIC_PRIVATE_QUERY",
                           json={"password": "SYNTHETIC_PRIVATE_PASSWORD"})
    with pytest.raises(AssertionError, match="期望业务码 200，实际 400") as error:
      result(response)
    assert "SYNTHETIC_PRIVATE" not in str(error.value) + caplog.text
  finally:
    client.close()
