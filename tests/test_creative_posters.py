import base64
import io
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image

from retouch_pipeline.creative_posters import (
    CREATIVE_STYLES,
    ImageRelayConfig,
    build_creative_prompt,
    generate_creative_poster,
    list_creative_styles,
)
from server.app import app


def _png_bytes(color=(120, 160, 200), size=(32, 48)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def test_list_and_compile_all_creative_styles():
    styles = list_creative_styles()
    assert len(styles) == 5
    ids = {s["id"] for s in styles}
    assert ids == set(CREATIVE_STYLES)
    for sid in ids:
        prompt = build_creative_prompt(sid, {"mood": "海风与静谧", "title": "Still Water"})
        assert len(prompt) > 150
    zine_zh = build_creative_prompt(
        "scenes-gathered-zine-v1-3",
        {"language": "zh", "accent_color": "朱红", "micro_text": "留白"},
    )
    assert "朱红" in zine_zh and "留白" in zine_zh and "8 个汉字" in zine_zh
    distill_solid = build_creative_prompt("scene-distillation-zine-v1-3", {"solid_color_block": True})
    assert "单色块模式" in distill_solid


def test_relay_protocols_images_chat_and_gemini():
    out_png = _png_bytes((220, 180, 140), (24, 36))
    out_b64 = base64.b64encode(out_png).decode("ascii")
    src = _png_bytes()

    # 1. images_edits protocol
    def h_edits(req):
        assert req.url.path.endswith("/images/edits")
        return httpx.Response(200, json={"data": [{"b64_json": out_b64}]})

    with patch("retouch_pipeline.creative_posters.httpx.Client", return_value=httpx.Client(transport=httpx.MockTransport(h_edits))):
        res = generate_creative_poster(
            src,
            "ink-postcard-split",
            ImageRelayConfig(base_url="https://relay.test/v1", api_key="k", model_id="gpt-image-1", protocol="images_edits"),
        )
        assert res["protocol_used"] == "images_edits"
        assert res["image_bytes"] == out_png

    # 2. chat_multimodal protocol (auto-detected for image-2.5)
    def h_chat(req):
        assert req.url.path.endswith("/chat/completions")
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": f"![poster](data:image/png;base64,{out_b64})"}}]},
        )

    with patch("retouch_pipeline.creative_posters.httpx.Client", return_value=httpx.Client(transport=httpx.MockTransport(h_chat))):
        res = generate_creative_poster(
            src,
            "scenes-gathered-zine-v1-3",
            ImageRelayConfig(base_url="https://relay.test/v1", api_key="k", model_id="gemini-2.5-flash-image", protocol="auto"),
        )
        assert res["protocol_used"] == "chat_multimodal"
        assert res["image_bytes"] == out_png

    # 3. gemini_native protocol
    def h_gem(req):
        assert ":generateContent" in req.url.path
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"inlineData": {"mimeType": "image/png", "data": out_b64}}]}}]},
        )

    with patch("retouch_pipeline.creative_posters.httpx.Client", return_value=httpx.Client(transport=httpx.MockTransport(h_gem))):
        res = generate_creative_poster(
            src,
            "surreal-pop-collage",
            ImageRelayConfig(base_url="https://generativelanguage.googleapis.com", api_key="k", model_id="gemini-2.5-flash-image", protocol="auto"),
        )
        assert res["protocol_used"] == "gemini_native"
        assert res["image_bytes"] == out_png


def test_creative_api_endpoints():
    client = TestClient(app)
    r = client.get("/api/v2/creative/styles")
    assert r.status_code == 200 and len(r.json()["styles"]) == 5

    p = client.post("/api/v2/creative/prompt", json={"style_id": "ink-postcard-split", "params": {"title": "Quiet Roofs"}})
    assert p.status_code == 200 and "Quiet Roofs" in p.json()["prompt"]

    out_png = _png_bytes((240, 210, 190), (20, 30))
    out_b64 = base64.b64encode(out_png).decode("ascii")

    def h_chat(req):
        return httpx.Response(200, json={"choices": [{"message": {"content": f"data:image/png;base64,{out_b64}"}}]})

    with patch("retouch_pipeline.creative_posters.httpx.Client", return_value=httpx.Client(transport=httpx.MockTransport(h_chat))):
        gen = client.post(
            "/api/v2/creative/generate",
            data={
                "style_id": "scenes-gathered-zine-v1-3",
                "base_url": "https://relay.test/v1",
                "model_id": "image-2.5-relay",
                "api_key": "secret",
                "protocol": "auto",
                "params_json": '{"mood": "安静克制"}',
            },
            files={"image": ("test.png", _png_bytes(), "image/png")},
        )
    assert gen.status_code == 200, gen.text
    body = gen.json()
    assert body["style_id"] == "scenes-gathered-zine-v1-3"
    assert body["image_data_url"].startswith("data:image/png;base64,")
