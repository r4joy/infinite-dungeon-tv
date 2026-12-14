from __future__ import annotations

import base64
import io
import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.campaign_store import CampaignStore
from app.character_forge import (
    CharacterForgeService,
    build_alpha_tabletop_token,
    decode_selfie_data_url,
)
from app.config import settings
from app.hub import DungeonHub
from app.live_actor import GeminiLiveActor
from app.main import app, hub, store
from app.models import PlayerCharacter


class QueueAwareMockActor:
    def __init__(self) -> None:
        self.cues: list[tuple[str, bool]] = []
        self.context_updates: int = 0

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def on_ptt_start(self, player: PlayerCharacter) -> None:
        pass

    async def on_ptt_audio(self, player: PlayerCharacter, pcm_16k_bytes: bytes) -> None:
        pass

    async def on_ptt_end(self, player: PlayerCharacter) -> None:
        pass

    async def inject_turn_text(self, text: str, trigger_reply: bool = True) -> None:
        self.cues.append((text, trigger_reply))

    async def enqueue_director_cue(self, text: str, trigger_reply: bool = True) -> None:
        self.cues.append((text, trigger_reply))

    async def push_context_update(self) -> None:
        self.context_updates += 1

    async def apply_runtime_settings(
        self,
        api_key: str | None = None,
        force_demo: bool | None = None,
        rotate_voice: bool = False,
    ) -> None:
        pass


def _make_synthetic_selfie_data_url() -> str:
    img = Image.new("RGB", (640, 480), (210, 175, 140))
    draw = ImageDraw.Draw(img)
    draw.ellipse((200, 90, 440, 360), fill=(242, 206, 178), outline=(30, 20, 15), width=6)
    draw.ellipse((255, 185, 290, 215), fill=(30, 30, 30))
    draw.ellipse((350, 185, 385, 215), fill=(30, 30, 30))
    draw.arc((270, 250, 370, 315), start=10, end=170, fill=(140, 45, 45), width=6)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def test_selfie_decoder_and_true_rgba_alpha_tabletop_token(tmp_path: Path) -> None:
    data_url = _make_synthetic_selfie_data_url()
    decoded = decode_selfie_data_url(data_url)
    assert decoded.mode == "RGB"
    assert max(decoded.size) <= 768

    # Build alpha token from an authentic ПЧК burlap portrait asset
    src_portrait = settings.media_dir / "hero_ranger.png"
    assert src_portrait.exists()
    out_token = tmp_path / "test_alpha_token.png"
    build_alpha_tabletop_token(src_portrait, out_token, size=320)

    assert out_token.exists()
    token_img = Image.open(out_token)
    assert token_img.mode == "RGBA"
    assert token_img.size == (320, 320)

    # All four outer corners MUST be 100% transparent (alpha == 0)
    for cx, cy in ((0, 0), (319, 0), (0, 319), (319, 319)):
        assert token_img.getpixel((cx, cy))[3] == 0
    # Center of the medallion MUST be opaque (alpha > 200)
    assert token_img.getpixel((160, 180))[3] > 200


@pytest.mark.asyncio
async def test_unlimited_drop_in_table_and_20_minute_auto_afk(tmp_path: Path) -> None:
    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    temp_store.state.hostSettings.forceDemoMode = True
    local_hub = DungeonHub(temp_store)
    mock_actor = QueueAwareMockActor()
    local_hub.attach_actor(mock_actor)

    forge = CharacterForgeService(api_key="")
    # Drop in 10 guests dynamically (PRD §3.1: no hard upper player cap!)
    for idx in range(10):
        hero, hook = await forge.forge_new_player(
            real_name=f"Гость_{idx + 1}",
            character_name=f"Авантюрист_{idx + 1}",
            vibe_tags=["Алкаш-маг", "Хитрый гоблин"],
            selfie_data_url=_make_synthetic_selfie_data_url() if idx == 0 else None,
            state=local_hub.state,
        )
        assert hook
        temp_store.register_forged_player(hero)

    assert len(local_hub.state.players) == 10
    player_entities = [e for e in local_hub.state.currentScene.mapGrid.entities if e.type == "player"]
    assert len(player_entities) == 10
    assert local_hub.state.players[0].likenessPhotoPath is not None

    # Simulate 21 minutes of inactivity for Player 1 -> Auto-AFK marks them AFK with comedic excuse
    stale_player = local_hub.state.players[0]
    stale_player.lastSeenAt = time.time() - (21 * 60)
    went_afk = await local_hub.check_inactive_players()
    assert len(went_afk) == 1
    assert stale_player.status == "afk"
    assert stale_player.afkReason != ""
    assert any("[DIRECTOR_CUE: PLAYER_AFK]" in cue[0] for cue in mock_actor.cues)

    # Manual toggle brings them right back to active
    await local_hub.handle_toggle_afk(stale_player.id)
    assert stale_player.status == "active"
    assert stale_player.afkReason == ""


@pytest.mark.asyncio
async def test_queue_safe_director_cue_waits_for_active_speaker(tmp_path: Path) -> None:
    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    local_hub = DungeonHub(temp_store)
    live_actor = GeminiLiveActor(local_hub)

    sent: list[tuple[str, bool]] = []

    async def fake_inject(text: str, trigger_reply: bool = True) -> None:
        sent.append((text, trigger_reply))

    live_actor.inject_turn_text = fake_inject  # type: ignore[method-assign]
    live_actor._session = object()  # simulate active Live WebSocket session
    local_hub.state.actor.status = "speaking"

    # While Master is mid-sentence, newcomer join cue is queued rather than cutting off speech
    await live_actor.enqueue_director_cue("[DIRECTOR_CUE: NEW_PLAYER_JOINED] Грыжа врывается!", trigger_reply=True)
    assert len(sent) == 0
    assert len(live_actor._pending_cues) == 1

    # Once Master turn completes -> queued cue flushes immediately!
    local_hub.state.actor.status = "listening"
    await live_actor._flush_pending_cues()
    assert len(sent) == 1
    assert "NEW_PLAYER_JOINED" in sent[0][0]
    assert sent[0][1] is True


def test_join_endpoint_selfie_spotlight_and_regeneration_e2e() -> None:
    store.reset_campaign()
    store.state.hostSettings.forceDemoMode = True
    mock_actor = QueueAwareMockActor()
    hub.attach_actor(mock_actor)

    with TestClient(app) as client:
        hub.attach_actor(mock_actor)
        store.state.hostSettings.forceDemoMode = True

        with client.websocket_connect("/ws/table") as ws_table:
            _ = ws_table.receive_json()  # initial state_sync

            resp = client.post(
                "/api/players/join",
                json={
                    "realName": "Денис",
                    "characterName": "Жора Капустный",
                    "vibeTags": ["Алкаш-маг", "Бард-решала"],
                    "selfieDataUrl": _make_synthetic_selfie_data_url(),
                },
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["isNew"] is True
            assert body["player"]["characterName"] == "Жора Капустный"
            assert body["entranceHook"] != ""

            # Drain table messages and verify onboarding_progress + player_joined_spotlight arrived!
            seen_types: set[str] = set()
            for _ in range(5):
                pkt = ws_table.receive_json()
                seen_types.add(pkt["type"])
                if pkt["type"] == "player_joined_spotlight":
                    assert pkt["hasSelfie"] is True
                    assert pkt["player"]["characterName"] == "Жора Капустный"
                    break
            assert "onboarding_progress" in seen_types
            assert "player_joined_spotlight" in seen_types
            assert any("NEW_PLAYER_JOINED" in c[0] for c in mock_actor.cues)
