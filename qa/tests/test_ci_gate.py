import json
from xml.etree import ElementTree as ET

import pytest

from qa.ci_gate import check, required


@pytest.mark.parametrize("mode", ["offline", "day8", "day9"])
def test_complete_gate(tmp_path, mode, monkeypatch):
  monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
  tree = ET.Element("testsuite")
  (tmp_path / "html").mkdir()
  (tmp_path / "html/index.html").write_text("report")
  (tmp_path / "results").mkdir()
  for i, name in enumerate(sorted(required(mode))):
    item = ET.SubElement(tree, "testcase", name=name)
    path = tmp_path / "results" / f"{i}-result.json"
    path.write_text(json.dumps({"status": "passed"}))
  xml = tmp_path / "junit.xml"
  ET.ElementTree(tree).write(xml)
  assert check(tmp_path, mode)
  path.write_text(json.dumps({"status": "failed"}))
  assert not check(tmp_path, mode)
  path.write_text(json.dumps({"status": "passed"}))
  for tag in ("skipped", "failure", "error"):
    marker = ET.SubElement(item, tag)
    ET.ElementTree(tree).write(xml)
    assert not check(tmp_path, mode)
    item.remove(marker)
  tree.remove(item)
  path.unlink()
  ET.ElementTree(tree).write(xml)
  assert not check(tmp_path, mode)


def test_missing_reports(tmp_path):
  assert not check(tmp_path, "offline")
