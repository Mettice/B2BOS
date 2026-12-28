"""Chat tests with invented emails. Claude is replaced by a fixed answer.

Run from backend/:  python -m pytest tests/test_chat.py
"""
import asyncio
import json
from types import SimpleNamespace

import pytest

from app.api import inbox
from app.schemas.chat import AssistantAnswer
from app.services import chat_service
from tests.test_inbox import client  # noqa: F401


@pytest.fixture(autouse=True)
def price_list(monkeypatch):
    monkeypatch.setattr(chat_service, "build_matcher", lambda: None)
    monkeypatch.setattr(chat_service, "list_prices", lambda: [{
        "id": 1, "category": "Soap", "name": "Olive Soap 100g",
        "units_per_case": 12, "case_text": "", "cases_per_pallet": 50,
        "unit_price": 0.85, "updated_at": ""
    }])


CONVERSATION = [{
    "direction": "inbound", "received_at": "2026-01-01", "subject": "Soap",
    "body": "Price for 1,200 boxes of soap?"
}]
REPLY = "Hello, our price is [PRICE: soap]."


def ask(monkeypatch, request, new_reply="", changed=True, history=()):
    sent = {}

    async def parse(**arguments):
        sent.update(json.loads(arguments["messages"][0]["content"]))
        return SimpleNamespace(
            stop_reason="end_turn",
            parsed_output=AssistantAnswer(
                answer="Done.", reply_changed=changed, new_reply=new_reply
            )
        )

    monkeypatch.setattr(
        chat_service, "client",
        SimpleNamespace(messages=SimpleNamespace(parse=parse))
    )

    result = asyncio.run(chat_service.ask_assistant(
        CONVERSATION, REPLY, [], list(history), request
    ))

    return result, sent


def test_a_price_the_person_gives_is_accepted(monkeypatch):
    result, sent = ask(
        monkeypatch, "The price is EUR 4.20", "Hello, our price is EUR 4.20."
    )

    assert result["reply"] == "Hello, our price is EUR 4.20."
    assert result["warnings"] == []
    assert sent["reply_now"] == REPLY


def test_a_price_nobody_gave_is_flagged(monkeypatch):
    result, _ = ask(
        monkeypatch, "Make it shorter", "Our price is EUR 3.90.",
        history=[{"role": "assistant", "text": "Maybe EUR 3.90?"}]
    )

    assert len(result["warnings"]) == 1 and "3.90" in result["warnings"][0]


def test_a_question_leaves_the_reply_alone(monkeypatch):
    result, _ = ask(monkeypatch, "How many boxes?", "Something", changed=False)

    assert result["reply"] is None


def test_the_page_can_chat_about_a_waiting_draft(client, monkeypatch):
    async def answer(**arguments):
        return {"answer": arguments["request"], "reply": None, "warnings": []}

    monkeypatch.setattr(inbox, "ask_assistant", answer)
    body = {"message": "Hi", "reply": "Hello"}

    assert client.post(
        "/api/drafts/2/chat", json=body
    ).json()["answer"] == "Hi"
    assert client.post("/api/drafts/99/chat", json=body).status_code == 409


@pytest.mark.parametrize("message", ["", "x" * 2001])
def test_empty_and_endless_messages_are_refused(client, message):
    assert client.post(
        "/api/drafts/2/chat", json={"message": message, "reply": ""}
    ).status_code == 422


def test_a_failure_explains_itself(client, monkeypatch):
    async def fail(**_):
        raise ValueError("No credit left")

    monkeypatch.setattr(inbox, "ask_assistant", fail)
    answer = client.post(
        "/api/drafts/2/chat", json={"message": "Hi", "reply": ""}
    )

    assert answer.status_code == 502
    assert "No credit left" in answer.json()["detail"]


def test_the_assistant_gets_the_list_price_and_may_use_it(monkeypatch):
    result, sent = ask(
        monkeypatch, "Fill in the price of olive soap",
        "Hello, our price is EUR 10.20 per case."
    )

    assert sent["price_list"][0]["eur_per_case"] == "10.20"
    assert result["warnings"] == []


def test_an_unrelated_product_is_not_sent(monkeypatch):
    assert chat_service.find_prices("Hello", "Make it shorter") == []


def test_generic_price_request_uses_email_context_and_fresh_list(monkeypatch):
    result, sent=ask(monkeypatch, 'Use the current list price', 'Our price is EUR 0.85 per unit, EXW.')
    assert sent['price_list'][0]['product']=='Olive Soap 100g'
    assert sent['price_list'][0]['source']=='Current reference price list'
    assert sent['price_list_status']['basis']=='net, EXW'
    assert not result['warnings']


def test_catalog_details_and_provenance_reach_the_assistant(monkeypatch):
    class Matcher:
        def look_up(self,*args,**kwargs):return {'carried':[],'similar':[]}
    monkeypatch.setattr(chat_service,'build_matcher',lambda:Matcher())
    monkeypatch.setattr(chat_service,'list_catalog_products',lambda:[{'id':7,'name':'Olive Soap 100g','category':'Soap','details':'24 pieces per case','page':4,'source':'catalog'}])
    monkeypatch.setattr(chat_service,'get_catalog_info',lambda:{'name':'Synthetic catalog.pdf','uploaded_at':'2026-12-27','unread_pages':[9]})
    result,sent=ask(monkeypatch,'Add its packing details','Packed in cases of 24 pieces.')
    details=sent['catalog_context']
    assert details['products'][0]['details']=='24 pieces per case'
    assert details['products'][0]['page']==4
    assert details['source']['unread_pages']==[9]
    assert not result['warnings']


def test_price_context_is_reloaded_after_a_price_change(monkeypatch):
    product={'id':1,'category':'Soap','name':'Olive Soap 100g','units_per_case':12,'case_text':'','cases_per_pallet':50,'unit_price':0.85,'updated_at':'2026-12-26'}
    monkeypatch.setattr(chat_service,'list_prices',lambda:[dict(product)])
    _,first=ask(monkeypatch,'Use the list price')
    product.update(unit_price=0.95,updated_at='2026-12-27')
    _,second=ask(monkeypatch,'Use the list price')
    assert first['price_list'][0]['eur_per_unit']=='0.85'
    assert second['price_list'][0]['eur_per_unit']=='0.95'
    assert second['price_list'][0]['updated_at']=='2026-12-27'


def test_chat_receives_sourced_deal_facts(client,monkeypatch):
    facts=[{'field':'destination','value':'Milan','quote':'Please deliver to Milan','received_at':'2026-12-27'}]
    monkeypatch.setattr(inbox,'get_facts_with_dates',lambda *_:facts)
    captured={}
    async def answer(**arguments):
        captured.update(arguments)
        return {'answer':'Done','reply':None,'warnings':[]}
    monkeypatch.setattr(inbox,'ask_assistant',answer)
    assert client.post('/api/drafts/2/chat',json={'message':'Check delivery details','reply':'Hello'}).status_code==200
    assert captured['facts']==facts


def test_truncated_json_keeps_draft(monkeypatch):
    async def parse(**arguments):
        assert arguments['max_tokens'] == 8192
        return AssistantAnswer.model_validate_json('{"answer":"unfinished')
    monkeypatch.setattr(chat_service, 'client', SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    with pytest.raises(ValueError, match='Your draft is unchanged') as exc:
        asyncio.run(chat_service.ask_assistant(CONVERSATION, REPLY, [], [], 'Edit'))
    assert 'unfinished' not in str(exc.value)


def test_token_limit_never_applies_partial_reply(monkeypatch):
    async def parse(**arguments):
        return SimpleNamespace(stop_reason='max_tokens', parsed_output=AssistantAnswer(answer='Done', reply_changed=True, new_reply='partial'))
    monkeypatch.setattr(chat_service, 'client', SimpleNamespace(messages=SimpleNamespace(parse=parse)))
    with pytest.raises(ValueError, match='cut off'):
        asyncio.run(chat_service.ask_assistant(CONVERSATION, REPLY, [], [], 'Edit'))
