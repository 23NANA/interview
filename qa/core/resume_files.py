"""只生成合成内容，所有文件均在内存中构造。"""
from base64 import b64decode
from io import BytesIO
from zipfile import ZipFile, ZipInfo
from xml.sax.saxutils import escape

import pymupdf


LIMIT = 10 * 1024 * 1024
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME = {"pdf": "application/pdf", "docx": DOCX, "gif": "image/gif"}


def pdf(text, size=None):
  def render(padding):
    with pymupdf.open() as doc:
      page = doc.new_page()
      page.insert_text((52, 75), text)
      page.insert_text((52, 95), "Experience: automated API tests with Python and SQL.")
      if padding:
        # 用标准 PDF 注释填充，不增加可见文本或附件。
        ref = page.get_contents()[-1]
        filler = (b"%" + b"x" * 198 + b"\n") * (padding // 200) + b" " * (padding % 200)
        doc.update_stream(ref, doc.xref_stream(ref) + filler, compress=False)
      return doc.tobytes(no_new_id=True)

  data = render(0)
  if size is None:
    return data
  # 内容流长度和 xref 偏移量也会影响最终大小。
  padding = size - len(data)
  for _ in range(4):
    if padding < 0:
      break
    data = render(padding)
    if len(data) == size:
      return data
    padding += size - len(data)
  raise ValueError("无法生成指定大小的 PDF")


def docx(text):
  buffer = BytesIO()
  root = "http://schemas.openxmlformats.org"
  parts = {
    "[Content_Types].xml": (
      f'<Types xmlns="{root}/package/2006/content-types">'
      '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
      f'<Override PartName="/word/document.xml" ContentType="{DOCX}.main+xml"/></Types>'
    ),
    "_rels/.rels": (
      f'<Relationships xmlns="{root}/package/2006/relationships">'
      f'<Relationship Id="rId1" Type="{root}/officeDocument/2006/relationships/officeDocument" '
      'Target="word/document.xml"/></Relationships>'
    ),
    "word/document.xml": (
      f'<w:document xmlns:w="{root}/wordprocessingml/2006/main"><w:body>'
      f'<w:p><w:r><w:t>{escape(text)}</w:t></w:r></w:p>'
      '<w:p><w:r><w:t>Experience: automated API tests with Python and SQL.</w:t></w:r></w:p>'
      '</w:body></w:document>'
    ),
  }
  with ZipFile(buffer, "w") as archive:
    for name, content in parts.items():
      archive.writestr(ZipInfo(name), content)
  return buffer.getvalue()


def make_file(case):
  name = case["filename"]
  ext = name.rsplit(".", 1)[1]
  text = "QA Engineer " + name.split(".")[0]
  if ext == "pdf":
    data = pdf(text, case["size"])
  elif ext == "docx":
    data = docx(text)
  elif ext == "gif":
    data = b64decode("R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==")
  else:
    raise ValueError("未知的测试文件类型")
  return name, data, MIME[ext]
