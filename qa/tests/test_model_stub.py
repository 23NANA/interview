from io import BytesIO
from types import SimpleNamespace

import pytest

from ..fixtures.model_stub import Handler, generate


def test_chunked_request():
  request = SimpleNamespace(
    headers={"Transfer-Encoding": "chunked"},
    rfile=BytesIO(b'3\r\n{"a\r\n4\r\n":1}\r\n0\r\n\r\n'),
  )
  assert Handler.read_body(request) == b'{"a":1}'


def test_unknown_prompt_fails():
  with pytest.raises(ValueError):
    generate("unrecognized task")
