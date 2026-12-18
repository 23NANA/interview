import pytest

from ...core.assertions import result

pytestmark = pytest.mark.live


def test_get_resume_list(resume_api):
  assert isinstance(result(resume_api.get_resume_list()), list)
