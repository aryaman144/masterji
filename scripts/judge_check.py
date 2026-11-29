"""Task 8 Step 5b (D53, D56, D59, D60): run the 8 relabelled items through the live judge.

  uv run python scripts/judge_check.py            # 3 passes, about 5 minutes
  uv run python scripts/judge_check.py --passes 1

Reads LLM_API_KEY etc. from the local .env (never printed). Each item is judged as the first
answer to its section's opener, with the real three-block prompt. Calls are spaced so the
account's 8K-tokens-a-minute limit is not hit. Pass bar (D56): no false credit, at least 7 of
8 matching per pass, judge time median and p95 within the 2.5 s budget (D60).
"""

import argparse
import asyncio
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from server.engine.machine import JudgeInput
from server.engine.types_provisional import load_pack_json
from server.llm.client import GroqClient
from server.llm.judge import GroqJudge

ITEMS = ROOT / "server" / "llm" / "tests" / "fixtures" / "judge_check.jsonl"
PACK = ROOT / "server" / "engine" / "tests" / "fixtures" / "sample_pack.json"
BUDGET_MS = 2500


def dotenv() -> dict[str, str]:
    out = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip("'\"")
    return out


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--passes", type=int, default=3)
    ap.add_argument("--gap", type=float, default=11.0, help="seconds between calls (rate limit)")
    ap.add_argument("--effort", default=None, help="override LLM_REASONING_EFFORT")
    ap.add_argument("--model", default=None, help="override LLM_MODEL")
    a = ap.parse_args()
    env = dotenv()
    model = a.model or env.get("LLM_MODEL", "openai/gpt-oss-120b")
    effort = a.effort or env.get("LLM_REASONING_EFFORT", "low")
    client = GroqClient(env["LLM_API_KEY"], model, effort, deadline_secs=8.0)
    judge = GroqJudge(client)
    pack = load_pack_json(PACK)
    sections = {s.id: s for s in pack.sections}
    items = [json.loads(line) for line in ITEMS.read_text(encoding="utf-8").splitlines() if line]
    print(f"model {model}, reasoning_effort {effort}, {len(items)} items x {a.passes} passes")
    times, passes_ok, worst_fc = [], [], 0
    for p in range(a.passes):
        match = fc = fr = fu_missing = failed = 0
        for it in items:
            s = sections[it["section_id"]]
            inp = JudgeInput(
                text=it["answer"],
                turn_id=it["id"],
                section=s,
                phase="explain",
                qa=((s.opener, it["answer"]),),
                states={x.id: "not_assessed" for x in pack.sections},
                earlier_questions=(),
                language="hi",
                followups_left=2,
                chapter_title=pack.title,
            )
            r = await judge(inp)
            times.append(client.last_ms)
            if not r.verdicts:
                failed += 1
                print(f"  p{p + 1} {it['id']} FAILED ({client.last_ms} ms)")
                await asyncio.sleep(a.gap)
                continue
            got = r.verdicts[0].status
            ok = got == it["expected"]
            match += ok
            fc += got == "shown" and it["expected"] == "not_shown"
            fr += got == "not_shown" and it["expected"] == "shown"
            need_fu = got == "not_shown"
            fu_missing += need_fu and r.follow_up is None
            fu = r.follow_up.question if r.follow_up else "-"
            note = r.verdicts[0].quote if got == "shown" else r.verdicts[0].missing
            print(
                f"  p{p + 1} {it['id']} {it['case']:24} exp {it['expected']:9} got {got:9} "
                f"{'ok ' if ok else 'XX '} {client.last_ms:5} ms | {note[:60]} | {fu}"
            )
            await asyncio.sleep(a.gap)
        good = fc == 0 and match >= 7 and failed == 0
        passes_ok.append(good)
        worst_fc = max(worst_fc, fc)
        print(
            f"pass {p + 1}: match {match}/8, false credit {fc}, false reject {fr}, "
            f"not_shown without follow-up {fu_missing}, failed {failed} -> {'PASS' if good else 'FAIL'}"
        )
    await client.aclose()
    v = sorted(times)
    med, p95 = statistics.median(v), v[max(0, round(0.95 * len(v)) - 1)]
    timing_ok = med <= BUDGET_MS and p95 <= BUDGET_MS
    print(
        f"judge time ms: median {med:.0f}, p95 {p95}, max {v[-1]} (budget {BUDGET_MS}) "
        f"-> {'PASS' if timing_ok else 'FAIL'}"
    )
    ok = all(passes_ok) and timing_ok
    print("D56 bar:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
