"""使用真实 HTTPX multipart 编码和内存响应，不连接后端。"""
from email.parser import BytesParser
from hashlib import sha256
from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

import httpx
import pytest
import pymupdf

from ..api.resume_api import ResumeApi
from ..core.base_client import BaseClient
from ..core.case_data import case_params
from ..core.resume_files import DOCX, LIMIT, make_file
from ..core.upload_flow import check_upload


def extract(content, mime):
  if mime == DOCX:
    with ZipFile(BytesIO(content)) as archive:
      return "".join(ElementTree.fromstring(archive.read("word/document.xml")).itertext())
  assert mime == "application/pdf"
  with pymupdf.open(stream=content, filetype="pdf") as document:
    return document[0].get_text()


class UploadStub:
  def __init__(self):
    self.rows = {7: {"id": 7}}
    self.deleted = []
    self.analyzed = False
    self.invalid_detail = False

  def __call__(self, request):
    def reply(data=None, code=200, message="success"):
      return httpx.Response(200, json={"code": code, "data": data, "message": message})

    path = request.url.path
    if path == "/api/auth/csrf":
      return reply({"headerName": "X-CSRF", "token": "demo"})
    if path == "/api/resumes":
      return reply([{"id": key} for key in self.rows])
    if request.method in ("DELETE", "POST"):
      assert request.headers["X-CSRF"] == "demo"
    if path != "/api/resumes/upload":
      key = int(path.split("/")[3])
      if request.method == "DELETE":
        self.deleted.append(key)
        self.rows.pop(key)
        return reply()
      if key not in self.rows:
        return reply(code=2001)
      return reply(dict(self.rows[key], fileSize=-1) if self.invalid_detail else self.rows[key])

    header = f"Content-Type: {request.headers['content-type']}\r\n\r\n".encode()
    part, = BytesParser().parsebytes(header + request.content).get_payload()
    assert part.get_param("name", header="Content-Disposition") == "file"
    filename = part.get_filename()
    content = part.get_payload(decode=True)
    if len(content) > LIMIT:
      return reply(code=400, message="文件大小超过限制")
    if content.startswith(b"GIF"):
      return reply(code=400, message="不支持的文件类型: image/gif")
    digest = sha256(content).hexdigest()
    for key, row in self.rows.items():
      if row.get("digest") == digest:
        history = {"analysis": {"overallScore": 80}} if self.analyzed else {"resume": row}
        return reply(dict(history, duplicate=True, storage={"resumeId": key}))
    key = max(self.rows) + 1
    row = dict(id=key, filename=filename, digest=digest, fileSize=len(content),
               resumeText=extract(content, part.get_content_type()), analyzeStatus="PENDING")
    self.rows[key] = row
    return reply(dict(resume=row, duplicate=False, storage={"resumeId": key}))


@pytest.fixture
def sandbox(settings):
  stub = UploadStub()
  client = BaseClient(settings, transport=httpx.MockTransport(stub))
  try:
    yield ResumeApi(client), stub
  finally:
    client.close()


@pytest.mark.parametrize("case", case_params("resume_upload"), indirect=True)
def test_multipart_flow(case, sandbox):
  api, stub = sandbox
  check_upload(api, case)
  assert set(stub.rows) == {7}
  assert stub.deleted == ([8] if case["expected"] == 200 else [])


PDF_CASE = dict(filename="qa-sample.pdf", size=None, repeat=True, expected=200)


def test_duplicate_with_history(sandbox):
  api, stub = sandbox
  stub.analyzed = True
  check_upload(api, PDF_CASE)
  assert stub.deleted == [8]


def test_existing_resume_preserved(sandbox):
  api, stub = sandbox
  stub.rows[7]["digest"] = sha256(make_file(PDF_CASE)[1]).hexdigest()
  with pytest.raises(AssertionError, match="命中已有简历"):
    check_upload(api, PDF_CASE)
  assert not stub.deleted


def test_cleanup_after_failure(sandbox):
  api, stub = sandbox
  stub.invalid_detail = True
  with pytest.raises(AssertionError):
    check_upload(api, PDF_CASE)
  assert stub.deleted == [8]
  assert set(stub.rows) == {7}


@pytest.mark.parametrize("size", [LIMIT, LIMIT + 1])
def test_pdf_boundary(size):
  assert len(make_file(dict(PDF_CASE, size=size))[1]) == size
