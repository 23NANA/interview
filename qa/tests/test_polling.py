import pytest

from ..core.polling import wait_completed


def test_poll_to_completion():
  states = iter(["PENDING", "PROCESSING", "COMPLETED"])
  row = wait_completed(lambda: {"status": next(states)}, "status", interval=0)
  assert row["status"] == "COMPLETED"


@pytest.mark.parametrize("state, error", [
  ("FAILED", AssertionError),
  ("INVALID", AssertionError),
  ("PROCESSING", TimeoutError),
])
def test_poll_stops(state, error):
  with pytest.raises(error):
    wait_completed(lambda: {"status": state}, "status", timeout=0)
