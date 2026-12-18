import os
from contextlib import ExitStack
from uuid import uuid4

import pytest

from .api.auth_api import AuthApi
from .api.knowledge_api import KnowledgeApi
from .api.resume_api import ResumeApi
from .config.settings import load_settings
from .core.assertions import result
from .core.base_client import BaseClient
from .core.case_data import generate_case
from .core.logger import setup_logger
from .core.reporting import attach_summary, describe_case, step


@pytest.fixture(autouse=True)
def report_case(request):
  describe_case(request)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
  report = (yield).get_result()
  if report.failed:
    attach_summary("失败定位", phase=report.when, test=item.name,
                   error=call.excinfo.typename if call.excinfo else "unknown")


def pytest_addoption(parser):
  parser.addoption("--day9", action="store_true", help="启用本机 Day 9 故障注入")
  parser.addoption("--day8", action="store_true", help="启用本机 18081 面试链路")
  parser.addoption("--uploads", action="store_true", help="启用可能触发模型调用的上传专项")
  parser.addoption("--env", choices=("dev", "test"), default="test", help="选择 QA 配置")
  parser.addoption("--data-seed", help="固定合成数据种子，用于重放失败用例")


def pytest_collection_modifyitems(config, items):
  if not config.getoption("--day9"):
    for item in items:
      if item.get_closest_marker("day9"):
        item.add_marker(pytest.mark.skip(reason="使用 --day9 启用故障注入"))
  if not config.getoption("--day8"):
    for item in items:
      if item.get_closest_marker("day8"):
        item.add_marker(pytest.mark.skip(reason="使用 --day8 启用隔离面试链路"))
  if not config.getoption("--uploads"):
    for item in items:
      if item.get_closest_marker("upload"):
        item.add_marker(pytest.mark.skip(reason="使用 --uploads 启用真实上传"))


@pytest.fixture(scope="session")
def data_seed(pytestconfig):
  return pytestconfig.getoption("--data-seed") or uuid4().hex


@pytest.fixture
def case(request, data_seed):
  print(f"重放参数 --data-seed={data_seed}")
  return generate_case(request.param, data_seed)


@pytest.fixture(scope="session")
def settings(pytestconfig):
  config = load_settings(pytestconfig.getoption("--env"))
  logger, handler = setup_logger(config.log_level)
  try:
    yield config
  finally:
    logger.removeHandler(handler)
    handler.close()


@pytest.fixture
def new_client(settings):
  """同一用例可创建多个独立会话，结束时统一释放。"""
  with ExitStack() as stack:
    def create():
      session = BaseClient(settings)
      stack.callback(session.close)
      return session

    yield create


@pytest.fixture
def client(new_client):
  return new_client()


@pytest.fixture
def auth_api(client):
  return AuthApi(client)


@pytest.fixture
def credentials():
  account = os.getenv("QA_ACCOUNT")
  password = os.getenv("QA_PASSWORD")
  if not account or not password:
    pytest.skip("请设置 QA_ACCOUNT 和 QA_PASSWORD")
  return {"account": account, "password": password}


@pytest.fixture
def login_client(client, auth_api, credentials):
  with step("登录测试账号"):
    user = result(auth_api.login(**credentials))
  try:
    assert user["id"] is not None
    if credentials["account"] not in (user["username"], user["email"]):
      raise AssertionError("当前用户与登录账号不匹配")
    assert result(auth_api.me())["id"] == user["id"]
    yield client
  finally:
    with step("退出并确认会话失效"):
      result(auth_api.logout())
      result(auth_api.me(), 401)


@pytest.fixture
def resume_api(login_client):
  return ResumeApi(login_client)


@pytest.fixture
def knowledge_api(login_client):
  return KnowledgeApi(login_client)
