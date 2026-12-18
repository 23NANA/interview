import time

from .reporting import attach_summary


def wait_completed(fetch, field, timeout=60, interval=1):
  """只轮询读接口。失败立即退出，超时附上观测到的状态变化。"""
  deadline = time.monotonic() + timeout
  changes = []
  try:
    while True:
      data = fetch()
      state = data[field]
      if not changes or state != changes[-1]:
        changes.append(state)
      if state == "COMPLETED":
        return data
      if state == "FAILED":
        raise AssertionError(f"{field} 任务失败")
      if state not in ("PENDING", "PROCESSING", None):
        raise AssertionError(f"{field} 未知状态")
      remaining = deadline - time.monotonic()
      if remaining <= 0:
        raise TimeoutError(f"{field} 等待超时，状态 {changes}")
      time.sleep(min(interval, remaining))
  finally:
    attach_summary("任务状态", field=field, states=changes)
