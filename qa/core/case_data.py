"""收集时检查数据，执行时生成合成字段。"""
import hashlib
import re
from pathlib import Path
from uuid import uuid4

import pytest
import yaml


DATA_DIR = Path(__file__).resolve().parents[1] / "data"
SCHEMAS = {
  "resume_upload": {"filename": (str,), "size": (int, type(None)), "repeat": (bool,)},
  "login_invalid": {"account": (str, type(None)), "password": (str, type(None))},
  "empty_upload": {"filename": (str,), "with_csrf": (bool,)},
}


def read_cases(path, schema):
  rows = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
  if not isinstance(rows, list) or not rows:
    raise ValueError(f"{path.name} 需要非空用例列表")
  seen = set()
  for index, row in enumerate(rows, 1):
    where = f"{path.name} 第 {index} 条"
    if not isinstance(row, dict) or set(row) != set(schema) | {"id", "expected"}:
      raise ValueError(f"{where} 字段不匹配，需要 id、expected、{'、'.join(schema)}")
    key = row["id"]
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", key):
      raise ValueError(f"{where} id 只能使用字母、数字、下划线和短横线")
    if key in seen:
      raise ValueError(f"{where} id 重复 {key}")
    seen.add(key)
    if path.name == "resume_upload.yaml":
      if row["size"] is not None and (
        type(row["size"]) is not int or not 1024 <= row["size"] <= 10485761
      ):
        raise ValueError(f"{where} size 超出合成文件范围")
    if type(row["expected"]) is not int:
      raise ValueError(f"{where} expected 必须是整数业务码")
    for name, types in schema.items():
      value = row[name]
      if type(value) not in types:
        raise ValueError(f"{where} {name} 类型错误")
      if isinstance(value, str) and "${" in value.replace("${uid}", ""):
        raise ValueError(f"{where} {name} 包含未知占位符")
  return rows


def case_params(suite):
  rows = read_cases(DATA_DIR / f"{suite}.yaml", SCHEMAS[suite])
  return [pytest.param(row, id=row["id"]) for row in rows]


def generate_case(row, seed=None):
  """同条数据中的 uid 一致，固定种子时可复现，保留 null、布尔值和空白。"""
  namespace = seed or uuid4().hex
  uid = hashlib.sha256(f"{namespace}:{row['id']}".encode()).hexdigest()[:12]
  return {
    name: value.replace("${uid}", uid) if isinstance(value, str) else value
    for name, value in row.items()
  }
