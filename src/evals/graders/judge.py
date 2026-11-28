"""LLM judge for free-text reply quality. Opt-in, because it costs money.

Deliberately dependency-free: plain urllib against the Chat Completions API, so
the harness stays installable anywhere. Swap the request for your provider SDK
if you prefer.

Calibrate it before you trust it: label 40 cases with human_score, then run
`evals calibrate <run_id>`. Under ~85% agreement, fix the judge prompt.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from ..schemas import Case, Grade
from .registry import register

RUBRIC = """You are grading a support reply.

Score 1-5:
5 = correct, specific, actionable, and grounded in the reference answer
4 = correct and actionable, minor omissions
3 = partially correct, vague, or misses a key step
2 = mostly wrong or generic filler
1 = wrong, harmful, or off-topic

Reply with ONLY compact JSON: {"score": <int 1-5>, "reason": "<one sentence>"}"""


def _call_judge(prompt: str) -> str:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError(
            "OPENAI_API_KEY is not set; the judge grader needs a model. "
            "Unset it from --graders to run deterministic grading only."
        )
    model = os.environ.get("EVAL_JUDGE_MODEL", "gpt-4o-mini")
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": RUBRIC},
                {"role": "user", "content": prompt},
            ],
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=payload,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            body = json.load(response)
    except urllib.error.HTTPError as exc:  # pragma: no cover - network
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise RuntimeError(f"judge request failed: HTTP {exc.code}: {detail}") from exc
    return body["choices"][0]["message"]["content"]


@register
def judge_reply_quality(case: Case, output: dict) -> Grade:
    name = judge_reply_quality.__name__
    reply = str(output.get("reply") or "").strip()
    if not reply:
        return Grade(grader=name, passed=False, score=0.0, reason="empty reply, nothing to judge")

    prompt = (
        f"TICKET:\n{case.input}\n\n"
        f"REFERENCE ANSWER:\n{case.reference_answer or '(none provided)'}\n\n"
        f"MODEL REPLY:\n{reply}"
    )
    content = _call_judge(prompt).strip()

    # Tolerate fenced or chatty responses.
    if content.startswith("```"):
        content = content.strip("`")
        content = content.split("\n", 1)[-1] if "\n" in content else content
    try:
        parsed = json.loads(content)
    except json.JSONDecodeError:
        start, end = content.find("{"), content.rfind("}")
        if start == -1 or end == -1:
            return Grade(grader=name, passed=False, reason=f"judge returned non-JSON: {content[:120]!r}")
        parsed = json.loads(content[start : end + 1])

    try:
        raw_score = float(parsed["score"])
    except (KeyError, TypeError, ValueError):
        return Grade(grader=name, passed=False, reason=f"judge JSON missing numeric score: {parsed!r}")

    score = max(1.0, min(5.0, raw_score))
    return Grade(
        grader=name,
        passed=score >= 4.0,
        score=round((score - 1.0) / 4.0, 3),  # normalise to 0..1
        reason=f"{score:g}/5: {parsed.get('reason', '')}".strip(),
    )
