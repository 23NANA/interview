import httpx

from qa.bailian.bridge import Bridge, CHAT, EMBED
from qa.bailian.report import usage


def test_bridge_forwards_only_fixed_paths_and_models():
  worker = Bridge("token", "unused", "qwen-plus", [])
  for path, model in [("/other", "qwen-plus"), (CHAT, "wrong"), (EMBED, "wrong")]:
    assert worker.forward(None, dict(path=path, body=dict(model=model)))[0] == 400
  worker.calls = [{}] * 60
  assert worker.forward(None, dict(path=CHAT, body={}))[0] == 400


def test_embedding_metadata_excludes_input_and_vector():
  calls = []
  bridge = Bridge("token", "unused", "qwen-plus", calls)
  def reply(request):
    assert request.url.host == "dashscope.aliyuncs.com"
    assert request.url.path.endswith("/v1/embeddings")
    return httpx.Response(200, json=dict(data=[dict(embedding=[.91234])],
                                        usage=dict(prompt_tokens=3, total_tokens=3)))
  with httpx.Client(transport=httpx.MockTransport(reply)) as client:
    bridge.forward(client, dict(path=EMBED, body=dict(model="text-embedding-v3", input=["secret"])))
  assert "secret" not in str(calls) and "91234" not in str(calls)
  assert usage(calls)[0][2:] == [1, 3, 0, 3]


def test_agent_return_evidence_is_bounded():
  calls = []
  worker = Bridge("token", "unused", "qwen-plus", calls)
  worker.phase = "agent"
  job = dict(path=CHAT, body=dict(model="qwen-plus", messages=[
    dict(role="tool", content="质量意识 private-content", tool_call_id="test-id")]))
  def reply(request):
    return httpx.Response(200, json=dict(usage={}, choices=[
      dict(finish_reason="stop", message=dict(content="final"))]))
  with httpx.Client(transport=httpx.MockTransport(reply)) as client:
    worker.forward(client, job)
  assert calls[0]["returned"] == "test-id" and calls[0]["skill_body"]
  assert "private-content" not in str(calls)
  assert "tool_choice" not in job["body"]
  calls.append(dict(phase="agent"))
  assert worker.forward(None, job)[0] == 400
