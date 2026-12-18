import pytest

from ...api.auth_api import AuthApi
from ...core.assertions import result
from ...core.case_data import case_params

pytestmark = pytest.mark.live


def test_session_isolation(login_client, new_client):
  """登录中的 Client 保持会话，另一个 Client 仍是匿名用户。"""
  result(AuthApi(new_client()).me(), 401)
  assert result(AuthApi(login_client).me())["id"] is not None


def test_login_by_email(login_client, credentials, new_client):
  current = result(AuthApi(login_client).me())
  if not current["email"]:
    pytest.skip("该测试账号未绑定邮箱")
  other = AuthApi(new_client())
  user = result(other.login(current["email"], credentials["password"]))
  try:
    assert user["id"] == current["id"]
  finally:
    result(other.logout())


def test_anonymous_me(auth_api):
  assert result(auth_api.me(), 401) is None


@pytest.mark.parametrize("case", case_params("login_invalid"), indirect=True)
def test_login_invalid(auth_api, case):
  result(auth_api.login(case["account"], case["password"]), case["expected"])
  result(auth_api.me(), 401)
