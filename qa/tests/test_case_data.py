import pytest
import yaml

from ..core.case_data import SCHEMAS, case_params, generate_case, read_cases


def test_replay():
  row = {"id": "demo", "account": "qa-${uid}", "password": "Demo-${uid}"}
  first = generate_case(row, "run1")
  assert first == generate_case(row, "run1")
  assert first != generate_case(row, "run2")
  assert first["account"][3:] == first["password"][5:]
  assert row["account"] == "qa-${uid}"
  assert generate_case(row, "run1")["account"] != generate_case(
    dict(row, id="other"), "run1"
  )["account"]


@pytest.mark.parametrize("case", case_params("login_invalid"), indirect=True)
def test_invalid_login_data(case):
  assert any(not (case[key] or "").strip() for key in ("account", "password"))
  assert case["expected"] == 400
  assert "${" not in str(case)


@pytest.mark.parametrize("case", case_params("empty_upload"), indirect=True)
def test_upload_data(case):
  assert case["filename"].endswith(".pdf")
  assert "${" not in case["filename"]
  assert case["expected"] == (400 if case["with_csrf"] else 403)


VALID = {"id": "test", "filename": "a.pdf", "with_csrf": True, "expected": 400}


@pytest.mark.parametrize(
  "rows,reason",
  [
    ([], "非空"),
    ([VALID, VALID], "重复"),
    ([{"id": "test"}], "字段"),
    ([dict(VALID, with_csrf="false")], "with_csrf"),
    ([dict(VALID, expected=True)], "expected"),
    ([dict(VALID, filename="${unknown}.pdf")], "占位符"),
  ],
)
def test_reject_invalid_dataset(tmp_path, rows, reason):
  path = tmp_path / "invalid.yaml"
  path.write_text(yaml.safe_dump(rows), encoding="utf-8")
  with pytest.raises(ValueError, match=reason):
    read_cases(path, SCHEMAS["empty_upload"])
