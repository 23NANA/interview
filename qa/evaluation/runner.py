import json
import os
from hashlib import sha256
from pathlib import Path
from time import perf_counter

import httpx
import yaml

QA = Path(__file__).resolve().parents[1]
DATA = QA / "data/resume_eval.yaml"
PROMPTS = QA.parent / "app/src/main/resources/prompts"


def dataset():
  return yaml.safe_load(DATA.read_text(encoding="utf-8"))


def collect(client, samples, repeats, model, budget, *, bailian=False):
  url = httpx.URL(os.environ["QA_EVAL_URL"])
  if url.scheme != "https" and not (
    url.scheme == "http" and url.host in ("localhost", "127.0.0.1", "::1")
  ):
    raise ValueError("仅支持 HTTPS 或本机 HTTP")
  if budget < len(samples) * repeats:
    raise ValueError("调用预算不足，未发出请求")
  headers = {"Authorization": "Bearer " + os.environ["QA_EVAL_KEY"]}
  system, user = [
    (PROMPTS / f"resume-analysis-{role}.st").read_text(encoding="utf-8")
    for role in ("system", "user")
  ]
  digest = sha256((system + "\0" + user).encode()).hexdigest()
  params = dict(model=model, temperature=0.2, response_format={"type": "json_object"})
  if bailian:
    params.update(max_tokens=2600, enable_thinking=False)
  for sample in samples:
    for i in range(1, repeats + 1):
      messages = [dict(role="system", content=system),
                  dict(role="user", content=user.replace("{resumeText}", sample["text"]))]
      row = dict(id=sample["id"], repeat=i, version=f"{model}@{digest[:12]}",
                 prompt_sha256=digest, parameters=params, output=None)
      start = perf_counter()
      stop = False
      try:
        res = client.post(url, headers=headers, json=dict(params, messages=messages))
        row["status"] = res.status_code
        if res.is_success:
          body = res.json()
          if isinstance(body, dict):
            row["usage"] = body.get("usage", {})
          row["served_model"] = body.get("model") if isinstance(body, dict) else None
          row["output"] = json.loads(body["choices"][0]["message"]["content"])
        else:
          row["error"] = f"HTTP {res.status_code}"
          stop = True
      except httpx.HTTPError as exc:
        row["error"] = type(exc).__name__
        stop = True
      except (KeyError, IndexError, TypeError, ValueError):
        row["error"] = "invalid_response"
      row["latency_ms"] = round((perf_counter() - start) * 1000)
      yield row
      if stop:
        return


def read_records(paths):
  digest = fingerprint()
  for path in paths:
    with path.open(encoding="utf-8-sig") as stream:
      for line in stream:
        if line.strip():
          row = json.loads(line)
          if row.get("dataset_sha256", digest) != digest:
            raise ValueError("样本集版本不一致")
          yield row


def fingerprint():
  return sha256(DATA.read_text(encoding="utf-8").encode()).hexdigest()
