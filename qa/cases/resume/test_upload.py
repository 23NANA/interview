import time

import pytest

from ...core.case_data import case_params
from ...core.upload_flow import check_upload


pytestmark = [pytest.mark.live, pytest.mark.upload]


@pytest.mark.parametrize("case", case_params("resume_upload"), indirect=True)
def test_resume_upload(case, resume_api):
  # 后端全局及单 IP 均限制每秒 5 次，按串行执行留出间隔。
  time.sleep(0.25)
  check_upload(resume_api, case, pause=lambda: time.sleep(0.25))
