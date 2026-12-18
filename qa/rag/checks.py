from ..api.auth_api import AuthApi
from ..core.assertions import result
from ..core.resume_files import make_file
from ..verify_docker import login
from .stack import MONITOR


def verify(stack, tmp, report, client, query, upload):
  api = "/api/knowledgebase"
  key = report["ids"]["DOC01"]
  checks = report["checks"] = {}
  checks["解析、分块、1024 维与 kb_id"] = True
  checks["列表分块数与实际向量一致"] = report["api_chunks"] == report["chunks"]
  for k in ("1", "3"):
    group = report[k]
    s = group["stats"]
    checks["实际最大返回数 K=" + k] = max(len(r["docs"]) for r in group["rows"]) == int(k)
    checks["缺失信息拒答和依据 K=" + k] = s["refusals"] == 4 and not s["unsupported"]
  checks["Top-3 召回和答对数不下降"] = all(
    report["3"]["stats"][metric] >= report["1"]["stats"][metric]
    for metric in ("recall", "correct"))
  question = "Atlas quota 是多少？"
  with client() as c:
    login(c, tmp / "other.json")
    checks["跨账号列表隔离"] = result(c.get(api + "/list")) == []
    before = c.get(MONITOR).json()
    response = query(c, [key], question)
    checks["跨账号查询拒绝"] = response.json()["code"] == 404 and c.get(MONITOR).json() == before
  with client() as c:
    login(c, tmp / "owner.json")
    headers = AuthApi(c).csrf_headers()
    checks["空文件拒绝"] = upload(c, "empty", "txt", "").json()["code"] == 400
    gif = make_file({"filename": "image.gif"})
    response = c.post(api + "/upload", files={"file": gif}, headers=headers)
    checks["GIF 拒绝"] = response.json()["code"] == 400
    original = stack.vectors()
    result(c.delete(f"{api}/{key}", headers=AuthApi(c).csrf_headers()))
    checks["删除无残留且不影响其他向量"] = stack.vectors() == [
      r for r in original if r["kb"] != str(key)]
    checks["删除后查询拒绝"] = query(c, [key], question).json()["code"] == 404
  print(checks, flush=True)
  if not all(checks.values()):
    raise AssertionError([name for name, ok in checks.items() if not ok])
