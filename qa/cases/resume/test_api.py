import pytest

from ...api.resume_api import ResumeApi
from ...core.assertions import result
from ...core.case_data import case_params

pytestmark = pytest.mark.live


def test_health(client):
  assert result(ResumeApi(client).health())["status"] == "UP"


@pytest.mark.parametrize("case", case_params("empty_upload"), indirect=True)
def test_session_and_empty_upload(resume_api, case):
  files = {"file": (case["filename"], b"", "application/pdf")}
  result(resume_api.upload_resume(files, with_csrf=case["with_csrf"]), case["expected"])
