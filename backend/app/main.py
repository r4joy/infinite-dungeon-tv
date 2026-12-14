from __future__ import annotations

import base64
import json
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .campaign_store import CHARACTER_ARCHETYPES, CampaignStore
from .certs import ensure_https_certificates
from .character_forge import CharacterForgeService
from .config import detect_lan_ip, settings
from .hub import DungeonHub
from .live_actor import GeminiLiveActor
from .models import HostSettingsPatch, JoinPlayerPayload
from .showcase import AutomatedShowcaseRunner

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("dungeon.main")

store = CampaignStore()
hub = DungeonHub(store)
actor = GeminiLiveActor(hub)
hub.attach_actor(actor)
character_forge = CharacterForgeService()
showcase_runner = AutomatedShowcaseRunner(hub, store)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_dirs()
    ensure_https_certificates(settings.certs_dir)
    hub.start_afk_watchdog()
    await actor.start()
    yield
    await hub.stop_afk_watchdog()
    await showcase_runner.stop(silent=True)
    await actor.stop()


app = FastAPI(
    title="Infinite Dungeon TV",
    description="AI Game Master в духе «Подземелий Чикен Карри» (FastAPI + Gemini 4 Live)",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "liveModel": settings.live_model,
        "actorMode": hub.state.actor.mode,
        "actorStatus": hub.state.actor.status,
        "playersCount": len(hub.state.players),
        "showcaseActive": showcase_runner.is_running,
    }


@app.get("/api/network-info")
async def network_info(request: Request) -> dict[str, Any]:
    origin = request.headers.get("origin") or str(request.base_url).rstrip("/")
    lan_ip = detect_lan_ip()
    scheme = "https" if (request.url.scheme == "https" or settings.use_https) else "http"
    port = request.url.port or settings.port
    lan_play_url = settings.public_base_url.rstrip("/") + "/play" if settings.public_base_url else f"{scheme}://{lan_ip}:{port}/play"
    return {
        "lanIp": lan_ip,
        "port": port,
        "httpsEnabled": settings.use_https,
        "joinUrl": lan_play_url,
        "browserOriginJoinUrl": f"{origin}/play",
        "caCertDownloadUrl": "/api/cert/ca.pem",
        "archetypes": [
            {
                "tag": a["tag"],
                "defaultName": a["defaultName"],
                "raceClass": a["raceClass"],
                "portraitUrl": a["portraitUrl"],
            }
            for a in CHARACTER_ARCHETYPES
        ],
    }


@app.get("/api/cert/ca.pem")
async def download_local_ca() -> FileResponse:
    _, _, ca_path = ensure_https_certificates(settings.certs_dir)
    if not ca_path.exists():
        raise HTTPException(status_code=404, detail="Local Root CA not generated")
    return FileResponse(
        ca_path,
        media_type="application/x-pem-file",
        filename="infinite-dungeon-local-ca.pem",
    )


@app.get("/api/state")
async def get_state() -> dict[str, Any]:
    return hub.state.model_dump(by_alias=True)


@app.post("/api/players/join")
async def join_player(payload: JoinPlayerPayload) -> dict[str, Any]:
    # Fast-path reconnect if existing playerId returns without requesting regeneration or new selfie
    if payload.playerId and not payload.regenerate and not payload.selfieDataUrl:
        existing = hub.get_player(payload.playerId)
        if existing:
            existing.status = "active"
            existing.afkReason = ""
            existing.lastSeenAt = time.time()
            if payload.realName.strip():
                existing.realName = payload.realName.strip()
            if payload.characterName.strip():
                existing.characterName = payload.characterName.strip()
            store.sync_player_map_entity(existing)
            store.save()
            await hub.broadcast_state()
            await actor.push_context_update()
            return {
                "player": existing.model_dump(by_alias=True),
                "isNew": False,
                "entranceHook": existing.entranceHook,
                "state": hub.state.model_dump(by_alias=True),
            }

    job_id = f"join_{uuid.uuid4().hex[:8]}"
    has_selfie = bool(payload.selfieDataUrl and payload.selfieDataUrl.strip())
    await hub.announce_onboarding_start(
        job_id=job_id,
        real_name=payload.realName.strip() or "Гость",
        character_name=payload.characterName.strip(),
        has_selfie=has_selfie,
    )
    try:
        target_pid = None if payload.regenerate else payload.playerId
        player, entrance_hook = await character_forge.forge_new_player(
            real_name=payload.realName,
            character_name=payload.characterName,
            vibe_tags=payload.vibeTags,
            selfie_data_url=payload.selfieDataUrl,
            state=hub.state,
            player_id=target_pid,
        )
        store.register_forged_player(player)
    finally:
        await hub.announce_onboarding_end(job_id)

    await hub.broadcast_state()
    await hub.broadcast_table(
        {
            "type": "player_joined_spotlight",
            "player": player.model_dump(by_alias=True),
            "entranceHook": entrance_hook,
            "hasSelfie": has_selfie,
        }
    )

    if not hub.state.hostSettings.masterPaused and not hub.showcase_active:
        cue = (
            f"[DIRECTOR_CUE: NEW_PLAYER_JOINED] За стол только что ворвался новый герой: "
            f"{player.characterName} (игрок {player.realName}, {player.raceClass}). "
            f"Сюжетный хук появления: {entrance_hook} "
            f"Предыстория: {player.backstory} "
            f"Органично и смешно вплети его появление в сцену «{hub.state.currentScene.name}», "
            f"заверши фирменной фразой «Добро пожаловать в игру, {player.characterName}!» и передай ему слово!"
        )
        await hub._send_director_cue(cue, trigger_reply=True)
    else:
        await actor.push_context_update()

    return {
        "player": player.model_dump(by_alias=True),
        "isNew": True,
        "entranceHook": entrance_hook,
        "state": hub.state.model_dump(by_alias=True),
    }


@app.post("/api/host/settings")
async def update_host_settings(patch: HostSettingsPatch) -> dict[str, Any]:
    global character_forge
    hs = hub.state.hostSettings
    if patch.toxicityLevel is not None:
        hs.toxicityLevel = patch.toxicityLevel
    if patch.floorMode is not None:
        hs.floorMode = patch.floorMode
    if patch.masterPaused is not None:
        hs.masterPaused = patch.masterPaused
        if patch.masterPaused:
            await hub.broadcast_table({"type": "gm_barge_in", "duckMusicRatio": 1.0})
    if patch.voiceVolume is not None:
        hs.voiceVolume = max(0.0, min(1.5, patch.voiceVolume))
    if patch.musicVolume is not None:
        hs.musicVolume = max(0.0, min(1.0, patch.musicVolume))
    if patch.afkTimeoutMinutes is not None:
        hs.afkTimeoutMinutes = max(1, min(120, int(patch.afkTimeoutMinutes)))
    voice_changed = False
    if patch.actorVoice is not None and patch.actorVoice != hs.actorVoice:
        hs.actorVoice = patch.actorVoice
        voice_changed = True
    if patch.affectiveDialog is not None and patch.affectiveDialog != hs.affectiveDialog:
        hs.affectiveDialog = patch.affectiveDialog
        voice_changed = True
    if patch.forceDemoMode is not None:
        hs.forceDemoMode = patch.forceDemoMode
    if patch.geminiApiKey is not None and patch.geminiApiKey.strip():
        character_forge = CharacterForgeService(api_key=patch.geminiApiKey.strip())

    store.save()
    await hub.broadcast_state()
    await actor.push_context_update()
    if patch.geminiApiKey is not None or patch.forceDemoMode is not None or voice_changed:
        await actor.apply_runtime_settings(
            api_key=patch.geminiApiKey,
            force_demo=patch.forceDemoMode,
            rotate_voice=voice_changed,
        )
    return {"hostSettings": hs.model_dump(), "actor": hub.state.actor.model_dump()}


@app.post("/api/campaign/reset")
async def reset_campaign() -> dict[str, Any]:
    await showcase_runner.stop(silent=True)
    new_state = store.reset_campaign()
    await hub.broadcast_state()
    await actor.push_context_update()
    return new_state.model_dump(by_alias=True)


@app.get("/api/showcase/manifest")
async def get_showcase_manifest() -> dict[str, Any]:
    beats = showcase_runner.load_manifest()
    return {"active": showcase_runner.is_running, "beats": beats}


@app.post("/api/showcase/run")
async def start_showcase() -> dict[str, Any]:
    return await showcase_runner.start()


@app.post("/api/showcase/stop")
async def stop_showcase() -> dict[str, Any]:
    return await showcase_runner.stop()


@app.post("/api/handouts/dismiss")
async def dismiss_handout() -> dict[str, Any]:
    hub.state.currentScene.activeHandout = None
    store.save()
    await hub.broadcast_state()
    return {"status": "ok"}


# -------------------------------------------------------------------------
# Real-time WebSockets: /ws/table (TV/PC) & /ws/play/{player_id} (Phones)
# -------------------------------------------------------------------------
@app.websocket("/ws/table")
async def ws_table_endpoint(ws: WebSocket) -> None:
    await hub.connect_table(ws)
    try:
        while True:
            raw = await ws.receive_text()
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
            elif mtype == "dismiss_handout":
                hub.state.currentScene.activeHandout = None
                store.save()
                await hub.broadcast_state()
            elif mtype == "set_director_lens":
                await hub.actor_tool_set_director_camera(
                    lens=str(msg.get("lens", "guy_ritchie")),
                    reason="Ручное переключение камеры хостом",
                )
            elif mtype == "run_showcase":
                await showcase_runner.start()
            elif mtype == "stop_showcase":
                await showcase_runner.stop()
            elif mtype == "trigger_intro":
                await showcase_runner.stop(silent=True)
                await actor.inject_turn_text(
                    "[DIRECTOR_CUE: EPISODE_INTRO] Сделай короткое, сочное и смешное вступление эпизода "
                    "в стиле «Подземелий Чикен Карри», представь сцену у эльфийской таможни и героев за столом!",
                    trigger_reply=True,
                )
            elif mtype == "cutscene_ended":
                await actor.inject_turn_text(
                    "[DIRECTOR_CUE: CUTSCENE_ENDED] Видео-катсцена завершилась. Продолжай вести сцену!",
                    trigger_reply=True,
                )
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect_table(ws)


@app.websocket("/ws/play/{player_id}")
async def ws_play_endpoint(ws: WebSocket, player_id: str) -> None:
    await hub.connect_player(player_id, ws)
    try:
        while True:
            packet = await ws.receive()
            if packet.get("type") == "websocket.disconnect":
                break
            if packet.get("bytes") is not None:
                # Raw binary 16kHz 16-bit mono PCM audio frame while PTT is held
                await hub.forward_ptt_audio(player_id, packet["bytes"])
                continue

            text_data = packet.get("text")
            if not text_data:
                continue
            msg = json.loads(text_data)
            mtype = msg.get("type")

            if mtype == "ping":
                await ws.send_text(json.dumps({"type": "pong"}))
            elif mtype == "ptt_start":
                await hub.request_ptt(player_id)
            elif mtype == "ptt_audio_b64":
                pcm = base64.b64decode(msg.get("pcmBase64", ""))
                await hub.forward_ptt_audio(player_id, pcm)
            elif mtype == "ptt_end":
                await hub.release_ptt(player_id, reason="release")
            elif mtype == "roll_d20":
                await hub.handle_player_roll(
                    player_id=player_id,
                    stat=msg.get("stat"),
                    advantage_mode=msg.get("advantageMode"),
                    burn_gold_coin=False,
                )
            elif mtype == "burn_coin_reroll":
                await hub.handle_player_roll(
                    player_id=player_id,
                    burn_gold_coin=True,
                )
            elif mtype == "use_ability":
                await hub.handle_use_ability(player_id, str(msg.get("abilityId", "")))
            elif mtype == "secret_whisper":
                await hub.handle_secret_whisper(player_id, str(msg.get("text", "")))
            elif mtype == "spot_easter_egg":
                await hub.handle_spot_easter_egg(player_id, str(msg.get("text", "")))
            elif mtype == "text_utterance":
                await hub.handle_player_text_utterance(player_id, str(msg.get("text", "")))
            elif mtype == "toggle_afk":
                await hub.handle_toggle_afk(player_id)
    except WebSocketDisconnect:
        pass
    finally:
        await hub.disconnect_player(player_id, ws)


# Mount generated/bundled media assets
app.mount("/media", StaticFiles(directory=str(settings.media_dir)), name="media")

# Serve built SPA routes (/table, /play, static assets) when frontend/dist exists
if (settings.frontend_dist_dir / "assets").exists():
    app.mount(
        "/assets",
        StaticFiles(directory=str(settings.frontend_dist_dir / "assets")),
        name="frontend-assets",
    )


@app.get("/{full_path:path}")
async def serve_spa(full_path: str):
    dist_index = settings.frontend_dist_dir / "index.html"
    candidate = settings.frontend_dist_dir / full_path
    if full_path and candidate.is_file():
        return FileResponse(candidate)
    if dist_index.is_file():
        return FileResponse(dist_index)
    return {
        "app": "Infinite Dungeon TV Backend",
        "message": "Frontend dev server runs on Vite or build frontend into frontend/dist.",
        "routes": ["/table", "/play", "/api/health"],
    }
