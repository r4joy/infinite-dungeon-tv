from __future__ import annotations

import json
from pathlib import Path

import pytest
from cryptography import x509
from fastapi.testclient import TestClient

from app.campaign_store import CampaignStore
from app.certs import ensure_https_certificates
from app.hub import DungeonHub
from app.main import app, hub, store
from app.models import PlayerCharacter, resolve_d20_roll
from app.prompts import build_actor_system_instruction


class RecordingMockActor:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []
        self.audio_bytes_received: int = 0

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    async def on_ptt_start(self, player: PlayerCharacter) -> None:
        self.events.append(("ptt_start", f"[SPEAKER: {player.characterName} ({player.realName})]"))

    async def on_ptt_audio(self, player: PlayerCharacter, pcm_16k_bytes: bytes) -> None:
        self.audio_bytes_received += len(pcm_16k_bytes)
        self.events.append(("ptt_audio", player.id))

    async def on_ptt_end(self, player: PlayerCharacter) -> None:
        self.events.append(("ptt_end", player.id))

    async def inject_turn_text(self, text: str, trigger_reply: bool = True) -> None:
        self.events.append(("inject", text))

    async def push_context_update(self) -> None:
        self.events.append(("context_update", "ok"))

    async def apply_runtime_settings(
        self,
        api_key: str | None = None,
        force_demo: bool | None = None,
        rotate_voice: bool = False,
    ) -> None:
        pass


def test_https_certificate_generation_includes_lan_ip_san(tmp_path: Path) -> None:
    cert_path, key_path, ca_path = ensure_https_certificates(
        tmp_path / "certs", extra_ips=["192.168.1.77"]
    )
    assert cert_path.exists() and key_path.exists()
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    dns_names = san.get_values_for_type(x509.DNSName)
    ip_addrs = [str(ip) for ip in san.get_values_for_type(x509.IPAddress)]
    assert "localhost" in dns_names
    assert "127.0.0.1" in ip_addrs
    assert "192.168.1.77" in ip_addrs


def test_d20_mechanics_and_gold_coin_crit_one_rule(tmp_path: Path) -> None:
    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    player, _ = temp_store.upsert_player(real_name="Рома", character_name="Витя Мамонтов")
    player.goldCoins = 2

    # Advantage takes max of 2d20
    adv_res = resolve_d20_roll(
        player, stat="dex", dc=15, advantage_mode="advantage", forced_rolls=[4, 17]
    )
    assert adv_res.chosenDie == 17
    assert adv_res.success is True

    # Normal failed roll (die = 4 != 1) allows Gold Coin reroll
    fail_res = resolve_d20_roll(
        player, stat="dex", dc=18, advantage_mode="normal", forced_rolls=[4]
    )
    assert fail_res.success is False
    assert fail_res.isCritFail is False
    assert fail_res.canBurnCoinReroll is True

    # Critical 1 FORBIDS Gold Coin reroll (PRD §2.3)
    crit1_res = resolve_d20_roll(
        player, stat="dex", dc=12, advantage_mode="normal", forced_rolls=[1]
    )
    assert crit1_res.isCritFail is True
    assert crit1_res.canBurnCoinReroll is False


@pytest.mark.asyncio
async def test_floor_lock_mutex_and_strict_audio_isolation(tmp_path: Path) -> None:
    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    local_hub = DungeonHub(temp_store)
    mock_actor = RecordingMockActor()
    local_hub.attach_actor(mock_actor)

    p1, _ = temp_store.upsert_player(real_name="Рома", character_name="Витя Мамонтов")
    p2, _ = temp_store.upsert_player(real_name="Гарик", character_name="Шнырь Капустный")

    table_inbox: list[dict] = []
    p1_inbox: list[dict] = []
    p2_inbox: list[dict] = []

    class FakeWS:
        def __init__(self, sink: list[dict]) -> None:
            self.sink = sink

        async def accept(self) -> None:
            pass

        async def send_text(self, raw: str) -> None:
            self.sink.append(json.loads(raw))

    ws_table = FakeWS(table_inbox)
    ws_p1 = FakeWS(p1_inbox)
    ws_p2 = FakeWS(p2_inbox)

    await local_hub.connect_table(ws_table)  # type: ignore[arg-type]
    await local_hub.connect_player(p1.id, ws_p1)  # type: ignore[arg-type]
    await local_hub.connect_player(p2.id, ws_p2)  # type: ignore[arg-type]

    # Player 1 presses PTT -> gets floor + triggers barge-in & 60% music ducking on /table
    granted_p1 = await local_hub.request_ptt(p1.id)
    assert granted_p1 is True
    assert local_hub.state.floor.activeSpeakerId == p1.id
    assert any(m["type"] == "gm_barge_in" and m["duckMusicRatio"] == 0.4 for m in table_inbox)

    # Player 2 presses PTT simultaneously -> rejected by Floor Lock mutex!
    granted_p2 = await local_hub.request_ptt(p2.id)
    assert granted_p2 is False
    assert any(
        m["type"] == "floor_denied" and m["activeCharacterName"] == "Витя Мамонтов"
        for m in p2_inbox
    )

    # Audio from P2 is ignored while P1 holds floor; audio from P1 streams through
    await local_hub.forward_ptt_audio(p2.id, b"\x00\x01" * 160)
    assert mock_actor.audio_bytes_received == 0
    await local_hub.forward_ptt_audio(p1.id, b"\x02\x03" * 320)
    assert mock_actor.audio_bytes_received == 640

    await local_hub.release_ptt(p1.id)
    assert local_hub.state.floor.activeSpeakerId is None

    # GM streams 24kHz PCM audio -> ONLY /table receives gm_audio_chunk, phones receive ZERO!
    await local_hub.stream_gm_audio_to_table(b"\x10\x00" * 400, sample_rate=24000)
    assert any(m["type"] == "gm_audio_chunk" for m in table_inbox)
    assert not any(m["type"] == "gm_audio_chunk" for m in p1_inbox)
    assert not any(m["type"] == "gm_audio_chunk" for m in p2_inbox)


def test_session_resumption_prompt_injects_gamestate_and_last_10_transcript_lines(tmp_path: Path) -> None:
    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    temp_store.upsert_player(real_name="Саша", character_name="Архимаг Валера")
    for idx in range(14):
        from app.models import TranscriptEntry

        temp_store.state.recentTranscript.append(
            TranscriptEntry(speaker="Мастер", role="gm", text=f"Реплика номер {idx}")
        )

    prompt = build_actor_system_instruction(temp_store.state, include_recent_transcript=True)
    assert "Архимаг Валера" in prompt
    assert "Пропавший самогон барона" in prompt
    assert "Реплика номер 13" in prompt
    assert "Реплика номер 4" in prompt
    assert "Реплика номер 2" not in prompt  # Only last 10 lines injected


def test_fastapi_endpoints_and_websockets_e2e() -> None:
    store.reset_campaign()
    store.state.hostSettings.forceDemoMode = True
    mock_actor = RecordingMockActor()
    hub.attach_actor(mock_actor)

    with TestClient(app) as client:
        # Re-attach mock actor after lifespan
        hub.attach_actor(mock_actor)
        store.state.hostSettings.forceDemoMode = True

        health = client.get("/api/health").json()
        assert health["status"] == "ok"

        j1 = client.post(
            "/api/players/join",
            json={"realName": "Рома", "characterName": "Витя Мамонтов", "vibeTags": ["Следопыт с паразитом"]},
        ).json()
        j2 = client.post(
            "/api/players/join",
            json={"realName": "Антон", "characterName": "Сэр Душнислав", "vibeTags": ["Душный паладин"]},
        ).json()
        p1_id = j1["player"]["id"]
        p2_id = j2["player"]["id"]
        assert p1_id != p2_id

        with client.websocket_connect("/ws/table") as ws_t, client.websocket_connect(
            f"/ws/play/{p1_id}"
        ) as ws_1, client.websocket_connect(f"/ws/play/{p2_id}") as ws_2:
            init_t = ws_t.receive_json()
            assert init_t["type"] == "state_sync"
            assert len(init_t["state"]["players"]) == 2
            _ = ws_1.receive_json()
            _ = ws_2.receive_json()

            ws_1.send_json({"type": "roll_d20", "stat": "dex", "advantageMode": "normal"})
            # Confirm dice_rolled arrives on table
            seen_roll = False
            for _ in range(4):
                pkt = ws_t.receive_json()
                if pkt["type"] == "dice_rolled":
                    seen_roll = True
                    assert pkt["result"]["characterName"] == "Витя Мамонтов"
                    break
            assert seen_roll is True


@pytest.mark.asyncio
async def test_director_camera_lenses_switch_scene_shots(tmp_path: Path) -> None:
    from app.nano_banana import DIRECTOR_LENS_PROMPTS, NanoBanana3Service

    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    local_hub = DungeonHub(temp_store)

    assert local_hub.state.currentScene.activeLens == "guy_ritchie"
    assert "ritchie" in local_hub.state.currentScene.backgroundImageUrl

    await local_hub.actor_tool_set_director_camera("tarantino", reason="Прицел арбалета!")
    assert local_hub.state.currentScene.activeLens == "tarantino"
    assert "tarantino" in local_hub.state.currentScene.backgroundImageUrl

    await local_hub.actor_tool_set_director_camera("tarantino_impact", reason="Лещ вяленым хариусом!")
    assert local_hub.state.currentScene.activeLens == "tarantino_impact"
    assert "impact" in local_hub.state.currentScene.backgroundImageUrl

    await local_hub.actor_tool_set_director_camera("wes_anderson", reason="Бюрократия КПП")
    assert local_hub.state.currentScene.activeLens == "wes_anderson"
    assert "anderson" in local_hub.state.currentScene.backgroundImageUrl

    svc = NanoBanana3Service(api_key="test")
    assert svc.MODEL_ID == "gemini-nano-banana-3"
    assert set(DIRECTOR_LENS_PROMPTS.keys()) == {
        "guy_ritchie",
        "tarantino",
        "tarantino_impact",
        "wes_anderson",
    }


def test_immutable_pop_culture_law_cannot_be_overridden(tmp_path: Path) -> None:
    from app.nano_banana import IMMUTABLE_POP_CULTURE_ART_LAW, NanoBanana3Service
    from app.prompts import (
        IMMUTABLE_POP_CULTURE_NARRATIVE_LAW,
        build_actor_system_instruction,
        build_director_system_instruction,
    )

    svc = NanoBanana3Service(api_key="test")
    for lens in ("guy_ritchie", "tarantino", "tarantino_impact", "wes_anderson"):
        p_scene = svc.compose_prompt("scene", "Plain empty room", director_lens=lens)  # type: ignore[arg-type]
        assert IMMUTABLE_POP_CULTURE_ART_LAW in p_scene

    for kind in ("portrait", "token", "handout_sepia", "vtt_map"):
        p_other = svc.compose_prompt(kind, "Simple subject")  # type: ignore[arg-type]
        assert IMMUTABLE_POP_CULTURE_ART_LAW in p_other

    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    for tox in ("soft", "standard", "trash"):
        temp_store.state.hostSettings.toxicityLevel = tox  # type: ignore[assignment]
        actor_inst = build_actor_system_instruction(temp_store.state)
        director_inst = build_director_system_instruction(temp_store.state)
        assert IMMUTABLE_POP_CULTURE_NARRATIVE_LAW in actor_inst
        assert IMMUTABLE_POP_CULTURE_NARRATIVE_LAW in director_inst


@pytest.mark.asyncio
async def test_easter_egg_spotting_awards_gold_coin_once(tmp_path: Path) -> None:
    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    local_hub = DungeonHub(temp_store)
    mock_actor = RecordingMockActor()
    local_hub.attach_actor(mock_actor)

    player, _ = temp_store.upsert_player(real_name="Рома", character_name="Витя Мамонтов")
    start_coins = player.goldCoins

    # Spot Heisenberg blue crystals in the cabbage cart!
    res1 = await local_hub.handle_spot_easter_egg(player.id, "Синие кристаллы Хайзенберга в капусте")
    assert res1["matched"] is True
    assert res1["alreadyFound"] is False
    assert player.goldCoins == start_coins + 1
    assert len(local_hub.state.currentScene.discoveredEasterEggs) == 1

    # Duplicate claim of the exact same Easter egg does not farm extra Gold Coins
    res2 = await local_hub.handle_spot_easter_egg(player.id, "Хайзенберг")
    assert res2["matched"] is True
    assert res2["alreadyFound"] is True
    assert player.goldCoins == start_coins + 1


def test_breganov_vocal_acting_score_and_affective_live_config(tmp_path: Path) -> None:
    from app.live_actor import GeminiLiveActor, synthesize_demo_voice_pcm

    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    local_hub = DungeonHub(temp_store)
    live_actor = GeminiLiveActor(local_hub)

    cfg = live_actor._build_live_config(use_affective=True)
    assert cfg.enable_affective_dialog is True
    assert cfg.temperature == 0.95
    assert cfg.speech_config is not None
    assert cfg.speech_config.language_code == "ru-RU"
    assert (
        cfg.speech_config.voice_config.prebuilt_voice_config.voice_name == "Charon"  # type: ignore[union-attr]
    )

    sys_inst = build_actor_system_instruction(temp_store.state)
    assert "Александра Бреганова" in sys_inst
    assert "Уважаемая ассистесса" in sys_inst
    assert "РЕГИСТР 3 — ВЫСОКОМЕРНЫЙ ЭЛЬФ" in sys_inst
    assert "РЕГИСТР 4 — ВИЗГЛИВО-ХРИПЛАЯ МЕЛОЧЬ" in sys_inst
    assert "РЕГИСТР 5 — ДРЕВНИЙ ХИЩНИК" in sys_inst

    segs = [
        {"register": "narrator", "text": "Бархатный рассказчик открывает сцену."},
        {"register": "elf", "text": "Секундочку, предъявите декларацию!"},
        {"register": "gnome", "text": "Убери руки, ушастый!"},
        {"register": "boss", "text": "Заткнись, ящер."},
        {"register": "assistant", "text": "Уважаемая ассистесса, дайте золотую монету."},
    ]
    pcm = synthesize_demo_voice_pcm("test", segments=segs)
    assert len(pcm) > 48000


@pytest.mark.asyncio
async def test_automated_showcase_manifest_and_audio_files(tmp_path: Path) -> None:
    from app.config import settings
    from app.showcase import AutomatedShowcaseRunner

    temp_store = CampaignStore(base_dir=tmp_path / "campaigns")
    local_hub = DungeonHub(temp_store)
    runner = AutomatedShowcaseRunner(local_hub, temp_store)

    beats = runner.load_manifest()
    assert len(beats) == 8
    roles = {b["role"] for b in beats}
    assert {"gm", "player", "player_and_gm"}.issubset(roles)
    cameras = {b["camera"] for b in beats}
    assert cameras == {"guy_ritchie", "tarantino", "wes_anderson", "tarantino_impact"}

    full_mp3 = settings.media_dir / "showcase" / "pck_full_playtest.mp3"
    assert full_mp3.exists() and full_mp3.stat().st_size > 100_000
    for beat in beats:
        rel_name = Path(beat["audioUrl"]).name
        mp3_file = settings.media_dir / "showcase" / rel_name
        assert mp3_file.exists() and mp3_file.stat().st_size > 10_000

    cast = runner._ensure_cast()
    assert set(cast.keys()) == {"vitya", "valera", "paladin"}
    assert len(local_hub.state.players) == 3

    started = await runner.start()
    assert started["status"] == "started"
    assert runner.is_running is True
    stopped = await runner.stop()
    assert stopped["status"] == "stopped"
    assert runner.is_running is False
