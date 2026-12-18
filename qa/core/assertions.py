from .reporting import safe_route, step


def result(response, expected=200):
  """同时校验 HTTP 和业务状态，避免输出含个人信息的完整响应。"""
  route = safe_route(response.request.url.path)
  with step(f"校验 {route} 的 HTTP 状态和业务码 {expected}"):
    assert response.status_code == 200, f"{route} HTTP={response.status_code}"
    body = response.json()
    if not isinstance(body, dict) or type(body.get("code")) is not int:
      raise AssertionError(f"{route} 响应缺少整数业务码")
    if body["code"] != expected:
      raise AssertionError(f"{route} 期望业务码 {expected}，实际 {body['code']}")
    return body.get("data")
