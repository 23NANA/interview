import logging
from time import perf_counter

import httpx

from .exceptions import ApiRequestError
from .reporting import attach_summary, safe_route, step

log = logging.getLogger("qa.http")


class BaseClient:
  """每个实例持有独立的 Cookie 和连接池，写请求不自动重试。"""

  def __init__(self, settings, *, transport=None):
    self._client = httpx.Client(
      base_url=settings.base_url, timeout=settings.timeout,
      trust_env=False, transport=transport,
    )

  def request(self, method, path, **kwargs):
    route = safe_route(path)
    with step(f"{method} {route}"):
      return self._send(method, path, route, **kwargs)

  def _send(self, method, path, route, **kwargs):
    attach_summary("请求摘要", method=method, path=route, multipart="files" in kwargs)
    start = perf_counter()
    log.debug("开始 %s %s", method, route)
    try:
      response = self._client.request(method, path, **kwargs)
    except httpx.RequestError as exc:
      message = f"{method} {route} {type(exc).__name__}"
      elapsed = round((perf_counter() - start) * 1000, 1)
      log.error("%s %.1fms", message, elapsed)
      attach_summary("请求失败", error=type(exc).__name__, elapsed_ms=elapsed)
      raise ApiRequestError(message) from None

    code = "-"
    if "json" in response.headers.get("content-type", ""):
      try:
        body = response.json()
        if isinstance(body, dict) and type(body.get("code")) is int:
          code = body["code"]
      except ValueError:
        code = "invalid-json"
    elapsed = round((perf_counter() - start) * 1000, 1)
    log.info("%s %s HTTP=%s code=%s %.1fms", method, route, response.status_code, code, elapsed)
    attach_summary("响应摘要", http=response.status_code, code=code, elapsed_ms=elapsed)
    return response

  def get(self, path, **kwargs):
    return self.request("GET", path, **kwargs)

  def post(self, path, **kwargs):
    return self.request("POST", path, **kwargs)

  def put(self, path, **kwargs):
    return self.request("PUT", path, **kwargs)

  def delete(self, path, **kwargs):
    return self.request("DELETE", path, **kwargs)

  def close(self):
    self._client.close()
