# tests/recommend/test_llm_link.py
# 추천 모듈 ↔ llm/ 연결 (llm_link.py). 실제 모델 없이 가짜 complete 함수로 시험한다.

import json

import pytest
from jsonschema import Draft202012Validator

from llm import LLMConfig, LLMOutputError
from src.recommend.llm_link import NonLocalLLMError, answer_schema, check_local, make_llm
from src.recommend.pipeline import recommend_state
from tests.recommend.test_recommend import GUIDE, INDEX_STATUS, REIMB, TODAY, bm, opt

LOCAL = LLMConfig(provider="ollama", model="fake-local", patient_data=True)


def test_local_config_passes():
    check_local(LOCAL)
    check_local(LLMConfig(provider="ollama", model="m", patient_data=True, host="http://localhost:11434"))


@pytest.mark.parametrize("cfg", [
    LLMConfig(provider="ollama", model="m", patient_data=True, host="http://192.168.0.10:11434"),   # 다른 PC
    LLMConfig(provider="ollama", model="m", patient_data=True, host="https://example.com"),          # 외부 서버
    LLMConfig(provider="anthropic", model="m", patient_data=True),                                  # 외부 provider
    LLMConfig(provider="ollama", model="m", patient_data=False),                                    # 보호 모드 꺼짐
])
def test_non_local_config_stops_before_sending(cfg):
    sent = []
    with pytest.raises(NonLocalLLMError):
        make_llm(config=cfg, complete=lambda *a: sent.append(a))
    assert sent == []


def test_answer_schema_is_llm_part_of_recommendation():
    schema = answer_schema()
    assert set(schema["properties"]) == {"options", "supportive_options", "tests_needed", "out_of_scope", "out_of_scope_reason", "conflicts"}
    Draft202012Validator.check_schema(schema)
    good = {"options": [opt()], "tests_needed": [], "out_of_scope": False, "conflicts": []}
    assert not list(Draft202012Validator(schema).iter_errors(good))
    assert list(Draft202012Validator(schema).iter_errors({**good, "patient_ref": "VC-1"}))   # LLM이 채우는 칸이 아님
    # LLM 양식은 $defs 없이 보내므로 $ref가 남으면 Ollama가 400을 돌려준다 (2026-11-30 copay_by_drug)
    assert "$ref" not in json.dumps(schema)


def test_make_llm_sends_prompt_with_schema_and_returns_dict():
    seen = {}

    def fake_complete(messages, schema, config):
        seen.update(messages=messages, schema=schema, config=config)
        return {"options": [opt()], "tests_needed": [], "out_of_scope": False, "conflicts": []}
    ask = make_llm(config=LOCAL, complete=fake_complete)
    out = ask("질문지")
    assert seen["messages"] == [{"role": "user", "content": "질문지"}] and seen["schema"] == answer_schema()
    assert out["options"][0]["therapy"] == "fulvestrant + capivasertib"


def test_recommend_accepts_dict_answer_from_llm_link():
    ask = make_llm(config=LOCAL, complete=lambda m, s, c: {"options": [opt()], "tests_needed": [],
                                                           "out_of_scope": False, "conflicts": []})
    rec, log, errors = recommend_state({}, bm(PIK3CA="positive"), GUIDE, REIMB, ask, INDEX_STATUS, "fake-local", TODAY)
    assert errors == [], errors
    assert [o["therapy"] for o in rec["options"]] == ["fulvestrant + capivasertib"]


def test_recommend_out_of_scope_when_llm_never_fits_schema():
    def broken(m, s, c):
        raise LLMOutputError("스키마에 맞지 않음")
    rec, log, errors = recommend_state({}, bm(), GUIDE, REIMB, make_llm(config=LOCAL, complete=broken), INDEX_STATUS,
                                 "fake-local", TODAY)
    assert errors == [] and rec["out_of_scope"] is True and rec["options"] == []
    assert any("스키마" in line for line in log)


def test_recommend_config_is_local_qwen():
    """llm/config.toml [recommend] (2026-11-02): 로컬 Ollama, 환자 데이터 허용, 이 PC 주소만. 모델은 README "LLM 모델"."""
    from llm import load_config
    cfg = load_config("recommend")
    check_local(cfg)
    assert (cfg.provider, cfg.model, cfg.patient_data) == ("ollama", "qwen3:14b", True)
    assert cfg.num_ctx >= 16384


def test_make_llm_asks_again_from_the_original_prompt_when_answer_never_fits():
    """complete_json이 끝내 JSON을 못 받으면, 깨진 답을 붙이지 않은 처음 질문지로 한 번 더 묻는다 (2026-12-09 VC-0119)."""
    calls = []

    def flaky(messages, schema, config):
        calls.append(messages)
        if len(calls) == 1:
            raise LLMOutputError("JSON이 아님: Unterminated string")
        return {"options": [opt()], "tests_needed": [], "out_of_scope": False, "conflicts": []}
    out = make_llm(config=LOCAL, complete=flaky)("질문지")
    assert calls == [[{"role": "user", "content": "질문지"}]] * 2 and out["options"][0]["therapy"] == "fulvestrant + capivasertib"
