import math
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import yaml


@dataclass(frozen=True)
class Settings:
  base_url: str
  timeout: float
  log_level: str


def load_settings(env):
  if env not in ("dev", "test"):
    raise ValueError("环境必须是 dev 或 test")
  path = Path(__file__).with_name(f"{env}.yaml")
  values = yaml.safe_load(path.read_text(encoding="utf-8"))
  url = os.getenv("QA_BASE_URL", values["base_url"])
  parts = urlsplit(url)
  if (parts.scheme not in ("http", "https") or not parts.hostname
      or parts.username is not None or parts.query or parts.fragment):
    raise ValueError("QA_BASE_URL 应是无凭据、查询参数和片段的 HTTP(S) 地址")
  timeout = float(values["timeout"])
  if not math.isfinite(timeout) or timeout <= 0:
    raise ValueError("timeout 必须是正数")
  return Settings(url.rstrip("/"), timeout, values["log_level"])
