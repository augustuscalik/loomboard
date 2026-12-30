"""Fake Anthropic API for the browser test: exercises the real SDK's streaming path at no cost.
Rule: a short answer if a tool result came in; "parça ekle" calls save_records, "Çizim:" calls edit_drawing; otherwise a plain answer."""
import json

from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse

app = FastAPI()
seen = []


def plan(body):
    last = body["messages"][-1]["content"]
    text = " ".join(b.get("text", "") for b in last if b["type"] == "text")
    images = sum(b["type"] == "image" for b in last)
    if any(b["type"] == "tool_result" for b in last):
        bad = [b for b in last if b["type"] == "tool_result" and b.get("is_error")]
        return "Araç hata verdi." if bad else "Tamam, hallettim.", None
    if "fiyat" in text and any(t["name"] == "web_search" for t in body.get("tools", [])):
        return "Web'de baktım: parça 3 dolar.", "web"
    if "parça ekle" in text:
        return "Ekliyorum.", ("save_records", {"kind": "parts", "records": [{"name": "Sahte röle", "qty": "2", "status": "buy"}]})
    if "Çizim:" in text:
        return "", ("edit_drawing", {"items": [{"id": "aku", "type": "battery", "x": 0, "y": 0}, {"id": "lamba", "type": "lamp", "x": 200, "y": 0}],
                                     "wires": [{"from": "aku.+", "to": "lamba.1"}]})
    return f"Merhaba, ben sahte Claude. {images} fotoğraf gördüm." if images else "Merhaba, ben sahte Claude.", None


@app.post("/v1/messages")
async def messages(request: Request):
    body = await request.json()
    seen.append({"beta": request.headers.get("anthropic-beta"), "key": request.headers.get("x-api-key") or request.headers.get("authorization"), "model": body["model"],
                 "system": body["system"] if isinstance(body["system"], str) else json.dumps(body["system"]), "tools": [t["name"] for t in body.get("tools", [])]})
    text, tool = plan(body)

    def events():
        ev = lambda t, **d: f"event: {t}\ndata: {json.dumps({'type': t, **d})}\n\n"
        yield ev("message_start", message={"id": "msg_sahte", "type": "message", "role": "assistant", "model": body["model"], "content": [],
                                           "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 1}})
        n = 0
        if tool == "web":  # server tool: the search, its result and the cited text arrive in the same response
            yield ev("content_block_start", index=0, content_block={"type": "server_tool_use", "id": "srvtoolu_sahte", "name": "web_search", "input": {}})
            yield ev("content_block_delta", index=0, delta={"type": "input_json_delta", "partial_json": '{"query": "fiyat"}'})
            yield ev("content_block_stop", index=0)
            yield ev("content_block_start", index=1, content_block={"type": "web_search_tool_result", "tool_use_id": "srvtoolu_sahte", "content": [
                {"type": "web_search_result", "url": "https://ornek.test/parca", "title": "Örnek parça sayfası", "encrypted_content": "abc", "page_age": None}]})
            yield ev("content_block_stop", index=1)
            yield ev("content_block_start", index=2, content_block={"type": "text", "text": "", "citations": []})
            yield ev("content_block_delta", index=2, delta={"type": "citations_delta", "citation": {
                "type": "web_search_result_location", "url": "https://ornek.test/parca", "title": "Örnek parça sayfası", "encrypted_index": "abc", "cited_text": "3 dolar"}})
            yield ev("content_block_delta", index=2, delta={"type": "text_delta", "text": text})
            yield ev("content_block_stop", index=2)
            yield ev("message_delta", delta={"stop_reason": "end_turn", "stop_sequence": None}, usage={"output_tokens": 200, "server_tool_use": {"web_search_requests": 1}})
            yield ev("message_stop")
            return
        if text:
            yield ev("content_block_start", index=n, content_block={"type": "text", "text": ""})
            for part in (text[:8], text[8:]):
                yield ev("content_block_delta", index=n, delta={"type": "text_delta", "text": part})
            yield ev("content_block_stop", index=n)
            n += 1
        if tool:
            raw = json.dumps(tool[1])
            yield ev("content_block_start", index=n, content_block={"type": "tool_use", "id": "toolu_sahte", "name": tool[0], "input": {}})
            for part in (raw[:20], raw[20:]):
                yield ev("content_block_delta", index=n, delta={"type": "input_json_delta", "partial_json": part})
            yield ev("content_block_stop", index=n)
        yield ev("message_delta", delta={"stop_reason": "tool_use" if tool else "end_turn", "stop_sequence": None}, usage={"output_tokens": 200})
        yield ev("message_stop")
    return StreamingResponse(events(), media_type="text/event-stream")


@app.get("/v1/models")
def models():
    return {"data": [], "has_more": False, "first_id": None, "last_id": None}


@app.get("/seen")
def seen_requests():
    return seen
