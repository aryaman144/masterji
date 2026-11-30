"""Live judge on recorded Groq responses (no network): mapping, quote check, one call per
turn, retries and the never-invent-a-verdict fallback, prompt shape (D34, D55)."""

import json
from pathlib import Path

import httpx

from server.engine.machine import JudgeInput, VivaMachine
from server.engine.types_provisional import load_pack_json
from server.llm.client import GroqClient, strict_schema
from server.llm.judge import JUDGE_SYSTEM, GroqJudge, JudgeOut, OpenerWriter

PACK = load_pack_json(
    Path(__file__).parents[2] / "engine" / "tests" / "fixtures" / "sample_pack.json"
)
S0, S1 = PACK.sections[0], PACK.sections[1]


def reply(**out) -> httpx.Response:
    body = {
        "status": "not_shown",
        "quote": "",
        "missing": "",
        "follow_up_question": None,
        "confidence": 0.8,
    } | out
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(body)}}]})


class Recorder:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(json.loads(request.content))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def judge_with(*responses) -> tuple[GroqJudge, Recorder]:
    rec = Recorder(*responses)
    client = GroqClient("k", "openai/gpt-oss-120b", transport=httpx.MockTransport(rec))
    return GroqJudge(client), rec


def inp(text: str, **kw) -> JudgeInput:
    base = {
        "text": text,
        "turn_id": "s2",
        "section": S0,
        "phase": "explain",
        "qa": ((S0.opener, text),),
        "states": {s.id: "not_assessed" for s in PACK.sections},
        "earlier_questions": (),
        "followups_left": 2,
        "chapter_title": PACK.title,
    }
    return JudgeInput(**(base | kw))


async def test_maps_shown_with_real_quote():
    judge, _ = judge_with(reply(status="shown", quote="Chlorophyll sunlight absorb karta"))
    r = await judge(inp("Paudhe mein chlorophyll sunlight absorb karta hai"))
    v = r.verdicts[0]
    assert (v.idea_id, v.status, v.quote, v.missing) == (
        S0.id,
        "shown",
        "Chlorophyll sunlight absorb karta",
        "",
    )
    assert r.follow_up is None


async def test_not_shown_carries_missing_and_follow_up():
    q = "पौधे को भोजन बनाने के लिए और किन चीज़ों की ज़रूरत होती है?"
    judge, _ = judge_with(
        reply(missing="Name the raw materials and oxygen " * 6, follow_up_question=q)
    )
    r = await judge(inp("dhoop se khana banta hai"))
    assert r.verdicts[0].status == "not_shown" and len(r.verdicts[0].missing) <= 120
    assert (
        r.follow_up is not None
        and r.follow_up.target_idea_id == S0.id
        and r.follow_up.question == q
    )


async def test_null_or_empty_question_gives_no_follow_up():
    for q in (None, "  "):
        judge, _ = judge_with(reply(follow_up_question=q))
        assert (await judge(inp("galat"))).follow_up is None


async def test_no_follow_up_when_none_left():
    judge, _ = judge_with(reply(follow_up_question="कुछ और?"))
    assert (await judge(inp("galat", followups_left=0))).follow_up is None


async def test_bad_quote_downgrades_to_not_shown():
    judge, _ = judge_with(reply(status="shown", quote="oxygen is released"))
    v = (await judge(inp("glucose banta hai"))).verdicts[0]
    assert v.status == "not_shown" and v.quote == ""


async def test_one_llm_call_per_turn_through_the_machine():
    judge, rec = judge_with(reply(), reply(status="shown", quote="sahi jawab"))
    m = VivaMachine(PACK, judge)
    m.start()
    await m.on_turn("haan")  # warm-up: no call
    await m.on_turn("pata nahi")  # starter cue: no call
    await m.on_turn("galat jawab")
    await m.on_turn("sahi jawab hai ye")
    assert len(rec.requests) == 2 and m.statuses[S0.id] == "shown_after_prompt"


async def test_retry_once_then_success():
    judge, rec = judge_with(httpx.Response(429), reply(status="shown", quote="sahi"))
    r = await judge(inp("sahi hai"))
    assert len(rec.requests) == 2 and r.verdicts[0].status == "shown"


async def test_two_failures_invent_no_verdict():
    judge, rec = judge_with(httpx.Response(503), httpx.ReadTimeout("slow"))
    r = await judge(inp("kuch bhi"))
    assert r.verdicts == [] and r.follow_up is None and judge.failures == 1
    assert len(rec.requests) == 2


async def test_failure_changes_no_state_and_uses_pack_follow_up():
    judge, _ = judge_with(httpx.Response(500), httpx.Response(500))
    m = VivaMachine(PACK, judge)
    m.start()
    await m.on_turn("haan")
    actions = await m.on_turn("jawab")
    assert m.statuses[S0.id] == "not_assessed"
    assert [a.text for a in actions if hasattr(a, "text")][-1] == S0.followups[0]


async def test_request_is_strict_schema_low_reasoning_no_reasoning_text():
    judge, rec = judge_with(reply())
    await judge(inp("jawab"))
    body = rec.requests[0]
    rf = body["response_format"]
    assert rf["type"] == "json_schema" and rf["json_schema"]["strict"] is True
    schema = rf["json_schema"]["schema"]
    assert schema["additionalProperties"] is False and set(schema["required"]) == set(
        schema["properties"]
    )
    assert schema["properties"]["follow_up_question"]["type"] == ["string", "null"]
    assert body["reasoning_effort"] == "low" and body["include_reasoning"] is False
    assert body["temperature"] == 0 and "stream" not in body


async def test_prompt_blocks_in_cache_order_without_earlier_answers():
    """D34: fixed system first, then topic, then state; D55: earlier answers left out."""
    judge, rec = judge_with(reply(), reply())
    earlier = ("पहले खंड का सवाल?",)
    await judge(inp("pehla jawab"))
    await judge(
        inp(
            "doosra jawab", section=S1, qa=((S1.opener, "doosra jawab"),), earlier_questions=earlier
        )
    )
    a, b = (r["messages"] for r in rec.requests)
    assert a[0] == b[0] == {"role": "system", "content": JUDGE_SYSTEM}  # cacheable prefix
    user = b[1]["content"]
    assert user.index("TOPIC") < user.index("STATE")
    assert S1.text in user and earlier[0] in user and "pehla jawab" not in user
    assert "Follow-ups left for this section: 2" in user


async def test_opener_writer_returns_question_or_none():
    rec = Recorder(
        httpx.Response(
            200,
            json={"choices": [{"message": {"content": json.dumps({"question": "श्वसन क्या है?"})}}]},
        ),
        httpx.Response(500),
        httpx.Response(500),
    )
    writer = OpenerWriter(GroqClient("k", "m", transport=httpx.MockTransport(rec)))
    assert await writer(PACK.title, S1, [], "hi") == "श्वसन क्या है?"
    assert await writer(PACK.title, S1, [], "hi") is None


def test_strict_schema_requires_every_field():
    s = strict_schema(JudgeOut)
    assert s["required"] == ["status", "quote", "missing", "follow_up_question", "confidence"]
    assert s["properties"]["status"]["enum"] == ["shown", "not_shown"]


async def test_machine_uses_valid_ai_opener_and_rejects_bad_ones():
    m = VivaMachine(PACK, judge_with()[0])
    m.start()
    assert m.upcoming_section() is S0
    assert not m.offer_opener(S0.id, "Explain photosynthesis")  # hi needs Devanagari
    assert not m.offer_opener(S0.id, "क" * 201)
    assert m.offer_opener(S0.id, "पौधे भोजन कैसे बनाते हैं, अपने शब्दों में बताओ?")
    actions = await m.on_turn("haan")
    assert "अपने शब्दों में बताओ" in actions[0].text and m.upcoming_section() is S1


# ---- Task 9: terms (D63) and re-teach (D64) writers -------------------------------------------
from server.llm.judge import ReteachWriter, TermsOut, TermsWriter


def recorded(*bodies) -> GroqClient:
    responses = [
        b
        if isinstance(b, httpx.Response)
        else httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(b)}}]})
        for b in bodies
    ]
    return GroqClient("k", "m", transport=httpx.MockTransport(Recorder(*responses)))


def test_strict_schema_nested_objects():
    s = strict_schema(TermsOut)
    inner = s["properties"]["sections"]["items"]
    assert s["additionalProperties"] is False and inner["additionalProperties"] is False
    assert inner["required"] == ["number", "terms"] and "$defs" not in s


async def test_terms_writer_maps_units_and_sends_definitions():
    rec = Recorder(
        httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "sections": [
                                        {
                                            "number": "5.2.1",
                                            "terms": ["photosynthesis", "प्रकाश संश्लेषण"],
                                        }
                                    ]
                                }
                            )
                        }
                    }
                ]
            },
        )
    )
    writer = TermsWriter(GroqClient("k", "m", transport=httpx.MockTransport(rec)))
    out = await writer(
        PACK, {"5.2.1": ["Photosynthesis is the process by which plants make food."]}
    )
    assert out == {"5.2.1": ["photosynthesis", "प्रकाश संश्लेषण"]}
    user = rec.requests[0]["messages"][1]["content"]
    assert "Photosynthesis is the process" in user and len(user) < 9000


async def test_terms_writer_failure_is_none():
    assert await TermsWriter(recorded(httpx.Response(500), httpx.Response(500)))(PACK, {}) is None


async def test_reteach_writer_returns_text_or_none():
    ok = "पौधे पर्णहरित की मदद से सूर्य के प्रकाश से भोजन बनाते हैं।"
    assert await ReteachWriter(recorded({"text": ok}))(PACK.title, S0, "hi") == ok
    assert await ReteachWriter(recorded({"text": "क" * 601}))(PACK.title, S0, "hi") is None
    assert (
        await ReteachWriter(recorded(httpx.Response(500), httpx.Response(500)))(
            PACK.title, S0, "hi"
        )
        is None
    )
