import re
from statistics import mean

REFUSE = ("抱歉，在选定的知识库中未检索到相关信息。请换一个更具体的关键词或补充上下文后再试。",
          "没有找到相关信息")


def measure(case, docs, context, answer, k):
  question, labels, facts = case
  wanted = set(labels)
  if len(docs) > k:
    raise ValueError("实际片段数超过 Top-K")
  hits = len(wanted.intersection(docs))
  refused = answer.strip() in REFUSE
  tokens = set(re.findall(r"[\w-]+", context))
  correct = set(answer.split()) == set(facts) and not refused if labels else refused
  rank = next((i for i, d in enumerate(docs, 1) if d in wanted), None)
  return dict(question=question, expected=labels, facts=facts, docs=docs, answer=answer,
              recall=hits / len(wanted) if wanted else None,
              precision=hits / k if wanted else None,
              rr=(1 / rank if rank else 0) if wanted else None,
              correct=correct, refused=refused,
              unsupported=[] if refused else [x for x in answer.split() if x not in tokens])


def summarize(rows):
  known = [r for r in rows if r["expected"]]
  unknown = [r for r in rows if not r["expected"]]
  if not known or not unknown:
    raise ValueError("需要可答题和资料不足题")
  stats = {key: round(mean(r[key] for r in known), 4)
           for key in ["recall", "precision", "rr"]}
  return dict(stats, questions=len(rows), answerable=len(known),
              correct=sum(r["correct"] for r in known),
              refusals=sum(r["correct"] for r in unknown), unknown=len(unknown),
              unsupported=sum(bool(r["unsupported"]) for r in rows),
              mean_ms=round(mean(r["ms"] for r in rows), 1))
