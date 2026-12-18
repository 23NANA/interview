"""Allure 可选集成。仅记录白名单字段，不附加原始 HTTP 报文。"""
import json
import re
from contextlib import nullcontext

try:
  import allure
except ImportError:
  allure = None


def step(title):
  return allure.step(title) if allure else nullcontext()


def attach_summary(name, **fields):
  if allure:
    allure.attach(json.dumps(fields, ensure_ascii=False, indent=2),
                  name=name, attachment_type=allure.attachment_type.JSON)


def safe_route(path):
  route = re.split(r"[?#]", path, maxsplit=1)[0]
  return re.sub(r"/(?:[0-9]+|[a-f0-9]{16})(?=/|$)", "/{id}", route)


def describe_case(request):
  if not allure:
    return
  item = request.node
  live = item.get_closest_marker("live") is not None
  module = item.module.__name__.split(".")[-1]
  features = {
    "test_fault_flow": "模型故障注入与 Redis 重试",
    "test_interview_flow": "面试全链路（固定模型响应）",
    "test_login": "用户认证",
    "test_api": "健康检查与简历上传",
    "test_resume": "简历管理",
    "test_upload": "简历上传专项",
    "test_upload_flow": "合成简历与上传流程",
    "test_knowledge": "知识库",
    "test_scores": "简历评分规则",
    "test_case_data": "数据驱动",
    "test_framework": "请求框架",
    "test_reporting": "报告与脱敏",
  }
  allure.dynamic.epic("业务接口" if live else "离线验证")
  allure.dynamic.feature(features.get(module, module))
  allure.dynamic.story(item.originalname or item.name)
  if hasattr(item, "callspec"):
    for key in item.callspec.params:
      allure.dynamic.parameter(key, item.callspec.id)
