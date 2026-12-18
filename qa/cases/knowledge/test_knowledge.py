import pytest

from ...core.assertions import result

pytestmark = pytest.mark.live


def test_get_knowledge_list(knowledge_api):
  assert isinstance(result(knowledge_api.get_knowledge_list()), list)
