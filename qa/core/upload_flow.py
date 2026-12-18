from contextlib import ExitStack

from .assertions import result
from .reporting import attach_summary, step
from .resume_files import make_file


def _ids(api):
  return {item["id"] for item in result(api.get_resume_list())}


def _remove(api, resume_id):
  with step("清理本轮新建简历并验证详情不可见"):
    result(api.delete_resume(resume_id))
    result(api.get_resume_detail(resume_id), 2001)


def check_upload(api, case, pause=lambda: None):
  filename, content, mime = make_file(case)
  original = _ids(api)
  tracked = set()
  with ExitStack() as cleanup:
    def upload(name, expected):
      response = api.upload_resume({"file": (name, content, mime)})
      # 先登记意外成功的记录，之后断言失败也会触发清理。
      body = response.json() if response.status_code == 200 else {}
      if isinstance(body, dict) and body.get("code") == 200:
        payload = body["data"]
        record = payload.get("resume") or {}
        key = record.get("id")
        if (payload.get("duplicate") is False and type(key) is int and key > 0
            and key not in original and key not in tracked and record.get("filename") == name):
          tracked.add(key)
          cleanup.callback(_remove, api, key)
      return result(response, expected), response

    with step("上传合成简历并校验业务结果"):
      attach_summary("文件信息", mime=mime, bytes=len(content))
      data, response = upload(filename, case["expected"])
      if case["expected"] == 400:
        reason = "文件大小超过限制" if case["size"] else "不支持的文件类型"
        if reason not in response.json()["message"]:
          raise AssertionError(f"拒绝原因不符，预期 {reason}")
        assert _ids(api) == original
        return
      assert data["duplicate"] is False, "命中已有简历，请换用新的数据种子"
      key = data["resume"]["id"]
      assert key in tracked
      assert data["storage"]["resumeId"] == key
      assert data["resume"]["analyzeStatus"] == "PENDING"

    with step("核对文件名、字节数与解析文本"):
      detail = result(api.get_resume_detail(key))
      assert detail["id"] == key
      assert detail["filename"] == filename
      assert detail["fileSize"] == len(content)
      if filename.split(".")[0] not in (detail.get("resumeText") or ""):
        raise AssertionError("文本缺少合成简历标记")

    if case["repeat"]:
      with step("同一内容改名重传，应复用简历 ID"):
        pause()
        repeated, _ = upload("copy-" + filename, 200)
        assert repeated["duplicate"] is True
        assert repeated["storage"]["resumeId"] == key
        assert "analysis" in repeated or repeated["resume"]["id"] == key
    assert _ids(api) == original | {key}
  with step("确认简历列表恢复到测试前"):
    assert _ids(api) == original
