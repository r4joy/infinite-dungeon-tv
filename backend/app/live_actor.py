from __future__ import annotations

import asyncio
import logging
import math
import random
import struct
import time
from typing import Any

from google import genai
from google.genai import types

from .config import settings
from .hub import DungeonHub
from .models import PlayerCharacter
from .prompts import build_actor_system_instruction

logger = logging.getLogger("dungeon.actor")


def build_actor_tools() -> list[types.Tool]:
    """Declare NON_BLOCKING show-control tools for Gemini 4 Live Actor (PRD §5.3)."""
    declarations = [
        types.FunctionDeclaration(
            name="request_dice_roll",
            description=(
                "Запросить у конкретного игрока бросок кубика d20 по характеристике против сложности DC. "
                "Подсвечивает кнопку броска на телефоне игрока и выводит плашку проверки на ТВ."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "playerId": {
                        "type": "string",
                        "description": "ID игрока (например p_xxxx) или имя персонажа.",
                    },
                    "stat": {
                        "type": "string",
                        "enum": ["str", "dex", "con", "int", "wis", "cha"],
                        "description": "Проверяемая характеристика.",
                    },
                    "dc": {
                        "type": "integer",
                        "description": "Сложность проверки (обычно от 10 до 18).",
                    },
                    "advantageMode": {
                        "type": "string",
                        "enum": ["normal", "advantage", "disadvantage"],
                        "description": "Режим броска: обычный, с преимуществом или с помехой.",
                    },
                    "reason": {
                        "type": "string",
                        "description": "Короткое ироничное описание проверки для плашки на ТВ.",
                    },
                },
                "required": ["playerId", "stat", "dc", "reason"],
            },
        ),
        types.FunctionDeclaration(
            name="award_gold_coin",
            description="Выдать игроку Золотую монету за гениальный отыгрыш, дерзкий ход или дико смешную реплику.",
            behavior=types.Behavior.NON_BLOCKING,
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "playerId": {"type": "string", "description": "ID игрока или имя персонажа."},
                    "reason": {"type": "string", "description": "За что выдана Золотая монета."},
                },
                "required": ["playerId", "reason"],
            },
        ),
        types.FunctionDeclaration(
            name="set_music_mood",
            description="Плавно переключить фоновую музыку на экране стола под текущую сцену.",
            behavior=types.Behavior.NON_BLOCKING,
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "mood": {
                        "type": "string",
                        "enum": ["tavern", "suspense", "battle", "comedy", "boss", "sad", "finale"],
                    }
                },
                "required": ["mood"],
            },
        ),
        types.FunctionDeclaration(
            name="show_handout",
            description="Вынести готовую карточку-реквизит (записку, список таможни, карту) поверх экрана ТВ.",
            behavior=types.Behavior.NON_BLOCKING,
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "handoutId": {"type": "string", "description": "ID карточки-реквизита."}
                },
                "required": ["handoutId"],
            },
        ),
        types.FunctionDeclaration(
            name="trigger_cutscene",
            description="Запустить предзагруженную полноэкранную видео-катсцену по сигналу [VIDEO_READY].",
            behavior=types.Behavior.NON_BLOCKING,
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "jobId": {"type": "string", "description": "ID готового видео-задания."}
                },
                "required": ["jobId"],
            },
        ),
        types.FunctionDeclaration(
            name="set_director_camera",
            description=(
                "Сменить операторский ракурс сцены: 'guy_ritchie' (дерзкий торг, аферы, броски d20 — 18mm от стола), "
                "'tarantino' (угроза оружием, саспенс, крит-провал, бой — взгляд снизу под прицел), "
                "или 'wes_anderson' (иногда: душная бюрократия, неловкая пауза — идеальная фронтальная симметрия)."
            ),
            behavior=types.Behavior.NON_BLOCKING,
            parameters_json_schema={
                "type": "object",
                "properties": {
                    "lens": {
                        "type": "string",
                        "enum": ["guy_ritchie", "tarantino", "tarantino_impact", "wes_anderson"],
                    },
                    "reason": {"type": "string"},
                },
                "required": ["lens"],
            },
        ),
    ]
    return [types.Tool(function_declarations=declarations)]


REGISTER_BASE_FREQS: dict[str, list[float]] = {
    "narrator": [122.0, 136.0, 128.0, 142.0, 116.0, 148.0],   # Бархатный баритон Бреганова
    "deadpan": [116.0, 120.0, 114.0, 122.0, 112.0, 118.0],    # Сухой вежливый покерфейс
    "assistant": [126.0, 138.0, 132.0, 144.0, 124.0, 136.0],  # «Уважаемая ассистесса...»
    "elf": [164.0, 182.0, 172.0, 190.0, 158.0, 178.0],        # Высокомерный тенор Эльфанаэла
    "gnome": [228.0, 256.0, 214.0, 268.0, 240.0, 276.0],      # Визгливый гном / гоблин
    "boss": [82.0, 92.0, 86.0, 96.0, 78.0, 90.0],             # Суббасовый дракон / Маска
}


def synthesize_demo_voice_pcm(
    text: str,
    sample_rate: int = 24000,
    segments: list[dict[str, str]] | None = None,
) -> bytes:
    """
    Generate multi-register speech-cadence PCM (24kHz 16-bit mono) for Demo Mode
    so the /table Web Audio PCM streaming pipeline, waveform visualizer, auto-ducking,
    and PTT barge-in cutoff reflect vocal timbre shifts across Narrator and NPCs.
    """
    active_segments = segments or [{"register": "narrator", "text": text}]
    out = bytearray()

    for seg in active_segments:
        seg_text = seg.get("text", "")
        reg = seg.get("register", "narrator")
        words = [w for w in seg_text.split() if w.strip()]
        if not words:
            continue
        pace = 0.09 if reg == "gnome" else (0.17 if reg == "boss" else 0.13)
        duration_sec = min(2.4, max(0.45, len(words) * pace))
        total_samples = int(sample_rate * duration_sec)
        buf = bytearray(total_samples * 2)

        base_freqs = REGISTER_BASE_FREQS.get(reg, REGISTER_BASE_FREQS["narrator"])
        phase = 0.0
        syl_sec = 0.085 if reg == "gnome" else (0.15 if reg == "boss" else 0.115)
        syllable_len = max(1, int(sample_rate * syl_sec))

        for i in range(total_samples):
            syl_idx = i // syllable_len
            pos_in_syl = (i % syllable_len) / syllable_len
            env = math.sin(math.pi * min(1.0, pos_in_syl * 1.15)) ** 1.4
            if syl_idx % 5 == 4:
                env *= 0.16
            edge_fade = min(1.0, i / 700.0, (total_samples - i) / 1100.0)
            freq = base_freqs[syl_idx % len(base_freqs)] * (1.0 + 0.025 * math.sin(i * 0.002))
            phase += 2.0 * math.pi * freq / sample_rate
            val = (
                0.62 * math.sin(phase)
                + 0.26 * math.sin(2.0 * phase + 0.3)
                + 0.12 * math.sin(3.0 * phase + 0.7)
            )
            pcm_int = int(max(-32000, min(32000, val * env * edge_fade * 10500)))
            struct.pack_into("<h", buf, i * 2, pcm_int)

        out.extend(buf)
        # Deliberate 140ms theatrical Breganov pause between register shifts
        out.extend(b"\x00\x00" * int(sample_rate * 0.14))

    return bytes(out) if out else (b"\x00\x00" * int(sample_rate * 0.5))


class GeminiLiveActor:
    """
    Persistent bidirectional voice Game Master powered by `gemini-4-live` (BidiGenerateContent)
    with Affective Dialog vocal acting, 9-minute idle auto-reconnect, Session Resumption,
    NON_BLOCKING show tools, explicit PTT speaker tagging, and multi-register ПЧК Demo Fallback.
    """

    def __init__(self, hub: DungeonHub) -> None:
        self.hub = hub
        self._api_key = settings.gemini_api_key
        self._force_demo = settings.demo_mode or hub.state.hostSettings.forceDemoMode
        self._resumption_handle: str | None = None
        self._session: Any | None = None
        self._runner_task: asyncio.Task[None] | None = None
        self._demo_speak_task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()
        self._reconnect_event = asyncio.Event()
        self._session_started_at: float = 0.0
        self._ptt_chunks_count: int = 0
        self._demo_turn_counter: int = 0
        self._in_Buffer_transcript: list[str] = []
        self._out_Buffer_transcript: list[str] = []
        self._active_ptt_speaker_label: str | None = None
        self._pending_cues: list[tuple[str, bool]] = []

    async def start(self) -> None:
        self._stop_event.clear()
        if self._runner_task and not self._runner_task.done():
            return
        self._runner_task = asyncio.create_task(self._main_loop())

    async def stop(self) -> None:
        self._stop_event.set()
        self._reconnect_event.set()
        if self._demo_speak_task and not self._demo_speak_task.done():
            self._demo_speak_task.cancel()
        if self._runner_task and not self._runner_task.done():
            self._runner_task.cancel()
            try:
                await self._runner_task
            except asyncio.CancelledError:
                pass

    async def apply_runtime_settings(
        self,
        api_key: str | None = None,
        force_demo: bool | None = None,
        rotate_voice: bool = False,
    ) -> None:
        changed = False
        if api_key is not None and api_key.strip():
            self._api_key = api_key.strip()
            self._resumption_handle = None
            changed = True
        if force_demo is not None and force_demo != self._force_demo:
            self._force_demo = force_demo
            self._resumption_handle = None
            changed = True
        if rotate_voice:
            self._resumption_handle = None
            changed = True
        if changed:
            self._reconnect_event.set()
            if self._session:
                try:
                    await self._session.close()
                except Exception:
                    pass

    async def _set_actor_status(
        self,
        status: str,
        mode: str | None = None,
        note: str | None = None,
    ) -> None:
        actor_info = self.hub.state.actor
        actor_info.status = status  # type: ignore[assignment]
        if mode:
            actor_info.mode = mode  # type: ignore[assignment]
        actor_info.model = settings.live_model
        if self._session_started_at > 0:
            actor_info.sessionAgeSec = int(time.time() - self._session_started_at)
        if note is not None:
            actor_info.statusNote = note
        await self.hub.broadcast_all({"type": "actor_status", "actor": actor_info.model_dump()})

    # -------------------------------------------------------------------------
    # Main Connection & Auto-Reconnect Loop (PRD §4.4)
    # -------------------------------------------------------------------------
    async def _main_loop(self) -> None:
        while not self._stop_event.is_set():
            if self._force_demo or not self._api_key:
                reason = (
                    "Включен Демо-режим ПЧК (без расхода токенов)"
                    if self._force_demo
                    else "GEMINI_API_KEY не задан — активен Демо-Актер ПЧК"
                )
                await self._run_demo_loop(reason)
                continue

            await self._set_actor_status(
                "reconnecting" if self.hub.state.actor.reconnectCount > 0 else "connecting",
                mode="gemini_live",
                note=f"Подключение к {settings.live_model} ({self.hub.state.hostSettings.actorVoice})...",
            )

            try:
                await self._run_single_live_session()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                err_str = str(exc)
                logger.warning("Gemini Live session closed/failed: %s", err_str)

                # If resumption handle expired, clear it and retry fresh immediately
                if self._resumption_handle and ("resum" in err_str.lower() or "handle" in err_str.lower()):
                    logger.info("Clearing expired session resumption handle and reconnecting...")
                    self._resumption_handle = None
                    continue

                # If API key is rejected (e.g. cloud proxy stand-in token or invalid key), fall back cleanly to Demo Mode
                if ("API key not valid" in err_str or "API_KEY_INVALID" in err_str) and settings.demo_fallback_enabled:
                    await self._run_demo_loop(
                        "Ключ отклонен API (в облаке нужен raw_secret или локальный .env) — активен Демо-Актер ПЧК"
                    )
                    continue

                await self._set_actor_status(
                    "reconnecting",
                    mode="gemini_live",
                    note="Переподключение голосового потока...",
                )
                await asyncio.sleep(1.5)

    async def _run_demo_loop(self, note: str) -> None:
        self._session = None
        self._session_started_at = time.time()
        self._reconnect_event.clear()
        await self._set_actor_status("demo_ready", mode="demo_fallback", note=note)
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            await asyncio.sleep(0.5)

    def _build_live_config(
        self, use_affective: bool, include_thinking: bool = True, include_lang: bool = True
    ) -> types.LiveConnectConfig:
        hs = self.hub.state.hostSettings
        resumption_cfg = (
            types.SessionResumptionConfig(handle=self._resumption_handle)
            if self._resumption_handle
            else types.SessionResumptionConfig()
        )
        return types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            temperature=0.95,
            enable_affective_dialog=True if (use_affective and hs.affectiveDialog) else None,
            thinking_config=(
                types.ThinkingConfig(thinking_level=types.ThinkingLevel.MINIMAL)
                if include_thinking
                else None
            ),
            speech_config=types.SpeechConfig(
                language_code="ru-RU" if include_lang else None,
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=hs.actorVoice or "Charon"
                    )
                ),
            ),
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
            ),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            session_resumption=resumption_cfg,
            system_instruction=build_actor_system_instruction(
                self.hub.state, include_recent_transcript=True
            ),
            tools=build_actor_tools(),
        )

    async def _run_single_live_session(self) -> None:
        # Prefer Affective Dialog acting on v1alpha for authentic Breganov & NPC voice morphing,
        # falling back cleanly to gemini-4-live on v1alpha/v1beta if needed.
        want_affective = self.hub.state.hostSettings.affectiveDialog
        attempts: list[tuple[str, str, bool, bool]] = (
            [
                (settings.affective_live_model, "v1alpha", True, False),
                (settings.live_model, "v1alpha", False, True),
                (settings.live_model, "v1beta", False, False),
            ]
            if want_affective
            else [
                (settings.live_model, "v1alpha", False, True),
                (settings.live_model, "v1beta", False, False),
            ]
        )

        last_exc: Exception | None = None
        for model_id, api_ver, use_aff, inc_think in attempts:
            client = genai.Client(
                api_key=self._api_key,
                http_options=types.HttpOptions(api_version=api_ver),
            )
            config = self._build_live_config(use_affective=use_aff, include_thinking=inc_think)
            self._reconnect_event.clear()
            try:
                async with client.aio.live.connect(model=model_id, config=config) as session:
                    self._session = session
                    self._session_started_at = time.time()
                    voice_label = self.hub.state.hostSettings.actorVoice
                    aff_tag = " • Affective Acting" if use_aff else ""
                    self.hub.state.actor.model = model_id
                    await self._set_actor_status(
                        "listening",
                        mode="gemini_live",
                        note=f"В эфире ({model_id} • {voice_label}{aff_tag})",
                    )

                    watchdog_task = asyncio.create_task(self._nine_minute_watchdog())
                    try:
                        await self._receive_loop(session)
                    finally:
                        self._session = None
                        watchdog_task.cancel()
                        self.hub.state.actor.reconnectCount += 1
                    return
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                last_exc = exc
                err_s = str(exc)
                if "API key not valid" in err_s or "API_KEY_INVALID" in err_s:
                    raise
                logger.info(
                    "Live connect attempt (model=%s, %s, affective=%s) failed (%s), trying next fallback...",
                    model_id,
                    api_ver,
                    use_aff,
                    err_s,
                )
        if last_exc:
            raise last_exc

    async def _nine_minute_watchdog(self) -> None:
        """
        PRD §4.4: Proactively rotate WebSocket every 9 minutes during an idle pause
        between utterances so players never hit the ~10-15 min stream ceiling mid-sentence.
        """
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            await asyncio.sleep(5.0)
            age = time.time() - self._session_started_at
            self.hub.state.actor.sessionAgeSec = int(age)
            if age >= settings.live_reconnect_seconds:
                is_idle = (
                    self.hub.state.floor.activeSpeakerId is None
                    and self.hub.state.actor.status != "speaking"
                )
                if is_idle:
                    logger.info("9-minute proactive idle session rotation triggered.")
                    self._reconnect_event.set()
                    if self._session:
                        await self._session.close()
                    return

    async def _receive_loop(self, session: Any) -> None:
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            async for msg in session.receive():
                if self._stop_event.is_set() or self._reconnect_event.is_set():
                    return

                if msg.session_resumption_update and msg.session_resumption_update.new_handle:
                    self._resumption_handle = msg.session_resumption_update.new_handle

                if msg.go_away:
                    logger.info("Received go_away from Gemini Live API; rotating session...")
                    self._reconnect_event.set()
                    return

                if msg.tool_call and msg.tool_call.function_calls:
                    asyncio.create_task(self._handle_tool_calls(session, msg.tool_call.function_calls))

                sc = msg.server_content
                if not sc:
                    continue

                if sc.input_transcription and sc.input_transcription.text:
                    self._in_Buffer_transcript.append(sc.input_transcription.text)

                if sc.model_turn and sc.model_turn.parts:
                    if self.hub.state.actor.status != "speaking":
                        await self._set_actor_status("speaking")
                    for part in sc.model_turn.parts:
                        if part.inline_data and part.inline_data.data:
                            # If someone holds PTT right now, suppress stale GM audio (barge-in)
                            if self.hub.state.floor.activeSpeakerId is None:
                                await self.hub.stream_gm_audio_to_table(
                                    part.inline_data.data, sample_rate=24000
                                )

                if sc.output_transcription and sc.output_transcription.text:
                    delta = sc.output_transcription.text
                    self._out_Buffer_transcript.append(delta)
                    await self.hub.broadcast_table({"type": "gm_subtitle_delta", "text": delta})

                if sc.interrupted:
                    self._out_Buffer_transcript.clear()
                    await self.hub.broadcast_table({"type": "gm_barge_in", "duckMusicRatio": 0.4})
                    await self._set_actor_status("listening")

                if sc.turn_complete:
                    if self._in_Buffer_transcript:
                        joined_in = "".join(self._in_Buffer_transcript).strip()
                        self._in_Buffer_transcript.clear()
                        if joined_in:
                            speaker = self._active_ptt_speaker_label or "Игрок"
                            await self.hub.append_transcript(speaker, "player", joined_in)
                    if self._out_Buffer_transcript:
                        joined_out = "".join(self._out_Buffer_transcript).strip()
                        self._out_Buffer_transcript.clear()
                        if joined_out:
                            await self.hub.append_transcript("Мастер", "gm", joined_out)
                    await self._set_actor_status("listening")
                    await self._flush_pending_cues()

    async def _handle_tool_calls(self, session: Any, function_calls: list[Any]) -> None:
        responses: list[types.FunctionResponse] = []
        for fc in function_calls:
            args = dict(fc.args or {})
            result: dict[str, Any]
            try:
                if fc.name == "request_dice_roll":
                    result = await self.hub.actor_tool_request_dice_roll(
                        player_id=str(args.get("playerId", "")),
                        stat=str(args.get("stat", "dex")),
                        dc=int(args.get("dc", 12)),
                        advantage_mode=str(args.get("advantageMode", "normal")),
                        reason=str(args.get("reason", "Проверка d20")),
                    )
                elif fc.name == "award_gold_coin":
                    result = await self.hub.actor_tool_award_gold_coin(
                        player_id=str(args.get("playerId", "")),
                        reason=str(args.get("reason", "Блестящий ход!")),
                    )
                elif fc.name == "set_music_mood":
                    result = await self.hub.actor_tool_set_music_mood(
                        mood=str(args.get("mood", "tavern"))
                    )
                elif fc.name == "show_handout":
                    result = await self.hub.actor_tool_show_handout(
                        handout_id=str(args.get("handoutId", ""))
                    )
                elif fc.name == "trigger_cutscene":
                    result = await self.hub.actor_tool_trigger_cutscene(
                        job_id=str(args.get("jobId", ""))
                    )
                elif fc.name == "set_director_camera":
                    result = await self.hub.actor_tool_set_director_camera(
                        lens=str(args.get("lens", "guy_ritchie")),
                        reason=str(args.get("reason", "")),
                    )
                else:
                    result = {"status": "unknown_tool"}
            except Exception as exc:
                logger.exception("Error executing Actor tool %s", fc.name)
                result = {"status": "error", "detail": str(exc)}

            responses.append(
                types.FunctionResponse(
                    id=fc.id,
                    name=fc.name,
                    response=result,
                    scheduling=types.FunctionResponseScheduling.SILENT,
                )
            )
        if responses and self._session is session:
            try:
                await session.send_tool_response(function_responses=responses)
            except Exception as exc:
                logger.warning("Failed sending tool response: %s", exc)

    # -------------------------------------------------------------------------
    # PTT Audio & Context Injection Interface
    # -------------------------------------------------------------------------
    async def on_ptt_start(self, player: PlayerCharacter) -> None:
        # Cancel any ongoing demo voice utterance immediately (barge-in!)
        if self._demo_speak_task and not self._demo_speak_task.done():
            self._demo_speak_task.cancel()

        self._ptt_chunks_count = 0
        self._active_ptt_speaker_label = f"{player.characterName} ({player.realName})"

        if self._session:
            try:
                await self._session.send_realtime_input(
                    text=f"[SPEAKER: {player.characterName} ({player.realName})]"
                )
                await self._session.send_realtime_input(activity_start=types.ActivityStart())
            except Exception as exc:
                logger.warning("Error on_ptt_start to Live API: %s", exc)

    async def on_ptt_audio(self, player: PlayerCharacter, pcm_16k_bytes: bytes) -> None:
        if not pcm_16k_bytes:
            return
        self._ptt_chunks_count += 1
        if self._session:
            try:
                await self._session.send_realtime_input(
                    audio=types.Blob(data=pcm_16k_bytes, mime_type="audio/pcm;rate=16000")
                )
            except Exception as exc:
                logger.warning("Error streaming PCM chunk to Live API: %s", exc)

    async def on_ptt_end(self, player: PlayerCharacter) -> None:
        if self._session:
            try:
                await self._session.send_realtime_input(activity_end=types.ActivityEnd())
            except Exception as exc:
                logger.warning("Error on_ptt_end to Live API: %s", exc)
            return

        # Demo Fallback Mode: respond in ПЧК voice after PTT release!
        if self.hub.state.actor.mode == "demo_fallback":
            await self.hub.append_transcript(
                f"{player.characterName} ({player.realName})",
                "player",
                f"🎙️ [Голосовая реплика в эфире — {max(1, self._ptt_chunks_count)} аудио-фреймов]",
            )
            self._launch_demo_response(
                trigger="ptt",
                player=player,
                context_text="",
            )

    async def inject_turn_text(self, text: str, trigger_reply: bool = True) -> None:
        if self._session:
            try:
                await self._session.send_client_content(
                    turns=types.Content(
                        role="user",
                        parts=[types.Part.from_text(text=text)],
                    ),
                    turn_complete=trigger_reply,
                )
                return
            except Exception as exc:
                logger.warning("Error injecting turn text to Live API: %s", exc)

        if self.hub.state.actor.mode == "demo_fallback" and trigger_reply:
            active_player = self.hub.state.players[-1] if self.hub.state.players else None
            for p in self.hub.state.players:
                if p.characterName in text or p.id in text:
                    active_player = p
                    break
            self._launch_demo_response(trigger="text", player=active_player, context_text=text)

    async def enqueue_director_cue(self, text: str, trigger_reply: bool = True) -> None:
        """
        Inject a hidden [DIRECTOR_CUE: ...] without cutting off an active PTT speaker or
        the Master mid-sentence. If the floor or Master is busy, queues until turn_complete.
        """
        await self.push_context_update()
        busy = (
            self.hub.state.floor.activeSpeakerId is not None
            or self.hub.state.actor.status == "speaking"
        )
        if busy and self._session is not None:
            self._pending_cues.append((text, trigger_reply))
            return
        await self.inject_turn_text(text, trigger_reply=trigger_reply)

    async def _flush_pending_cues(self) -> None:
        if not self._pending_cues or self.hub.state.floor.activeSpeakerId is not None:
            return
        batch = list(self._pending_cues)
        self._pending_cues.clear()
        combined = "\n".join(item[0] for item in batch)
        should_reply = any(item[1] for item in batch)
        await self.inject_turn_text(combined, trigger_reply=should_reply)

    async def push_context_update(self) -> None:
        if self._session:
            try:
                await self._session.send_context_update(
                    system_instruction=build_actor_system_instruction(
                        self.hub.state, include_recent_transcript=False
                    )
                )
            except Exception as exc:
                logger.warning("Context update skipped: %s", exc)

    # -------------------------------------------------------------------------
    # Expressive ПЧК Demo Actor (Zero-Token Mode)
    # -------------------------------------------------------------------------
    def _launch_demo_response(
        self,
        trigger: str,
        player: PlayerCharacter | None,
        context_text: str,
    ) -> None:
        if self._demo_speak_task and not self._demo_speak_task.done():
            self._demo_speak_task.cancel()
        self._demo_speak_task = asyncio.create_task(
            self._demo_respond_coro(trigger=trigger, player=player, context_text=context_text)
        )

    async def _demo_respond_coro(
        self,
        trigger: str,
        player: PlayerCharacter | None,
        context_text: str,
    ) -> None:
        await asyncio.sleep(0.25)
        self._demo_turn_counter += 1
        char_name = player.characterName if player else "Путник"
        pid = player.id if player else ""

        post_tool: tuple[str, dict[str, Any]] | None = None

        segments: list[dict[str, str]]
        if "[EASTER_EGG_SPOTTED]" in context_text:
            segments = [
                {
                    "register": "narrator",
                    "text": f"Густой речной туман на секунду замирает, когда {char_name} указывает пальцем прямо в сокровенную деталь сцены.",
                },
                {
                    "register": "elf",
                    "text": "Секундочку... Откуда этот бродяга знает древние хроники?!",
                },
                {
                    "register": "assistant",
                    "text": f"Уважаемая ассистесса, дайте, пожалуйста, {char_name} золотую монету — за безупречный культурный код. Что делаете дальше, господа?",
                },
            ]
        elif "[DIRECTOR_CUE: NEW_PLAYER_JOINED]" in context_text and player:
            hook_line = (
                f"{char_name} ({player.raceClass.lower()}) врывается в сцену: {player.entranceHook}"
                if player.entranceHook
                else (
                    f"Деревянная дверь лесной будки с полумесяцем распахивается с треском, и на мокрые доски пирса "
                    f"вываливается {char_name} — {player.raceClass.lower()}."
                )
            )
            segments = [
                {
                    "register": "narrator",
                    "text": hook_line,
                },
                {
                    "register": "elf",
                    "text": "Секундочку! Это ещё кто такой?! Предъявите санитарную декларацию!",
                },
                {
                    "register": "deadpan",
                    "text": f"Добро пожаловать в игру, {char_name}. Твой ход — как будешь выкручиваться?",
                },
            ]
        elif "[DIRECTOR_CUE: PLAYER_AFK]" in context_text and player:
            excuse = player.afkReason or "застрял головой в бочке с квашеной капустой"
            segments = [
                {
                    "register": "deadpan",
                    "text": f"Тем временем {char_name} {excuse}. Не будем ему мешать — кто берёт инициативу на себя?",
                }
            ]
        elif "КРИТИЧЕСКАЯ 1" in context_text:
            segments = [
                {
                    "register": "deadpan",
                    "text": (
                        f"Критическая неудача. {char_name}, ты делаешь исполненный достоинства шаг вперед, "
                        f"поскальзываешься на листе квашеной капусты и роняешь банку синих кристаллов прямо на сапоги инспектора."
                    ),
                },
                {
                    "register": "gnome",
                    "text": "Ага, попались, контрабандисты! Шманай их телегу, вяжи их, вяжи!",
                },
                {
                    "register": "deadpan",
                    "text": "Напиши, пожалуйста, что репутация отряда только что пробила дно. Кто будет спасать этого гения тактики?",
                },
            ]
            post_tool = ("mood", {"mood": "battle"})
        elif "НАТУРАЛЬНАЯ 20" in context_text:
            segments = [
                {
                    "register": "narrator",
                    "text": (
                        f"Критическая удача! Время над речным мостом вязнет, словно в янтаре: {char_name} "
                        f"уклоняется от деревянных ложек и казенных печатей под прямым углом."
                    ),
                },
                {
                    "register": "boss",
                    "text": "Невероятно... Он начинает верить. Ложки действительно нет.",
                },
                {
                    "register": "assistant",
                    "text": "Уважаемая ассистесса, дайте, пожалуйста, золотую монету избранному. Шлагбаум приоткрыт — гоните телегу на мост?",
                },
            ]
            if pid:
                post_tool = ("coin", {"playerId": pid, "reason": "Натуральная 20 в стиле Избранного!"})
        elif "[БРОСОК D20" in context_text and "УСПЕХ" in context_text:
            segments = [
                {
                    "register": "deadpan",
                    "text": f"И это успех. Отлично, {char_name}.",
                },
                {
                    "register": "elf",
                    "text": "Допустим, я вам почти поверил. Знаете, как в столице называют четвертьфунтовый пирог с капустой? Рояль с капустой.",
                },
                {
                    "register": "narrator",
                    "text": "Пока Эльфанаэл задумчиво гладит белого кота за тарелкой салата, сонный стражник тянется к рогоже на телеге. Ваш ход.",
                },
            ]
        elif "[БРОСОК D20" in context_text and "ПРОВАЛ" in context_text:
            segments = [
                {
                    "register": "deadpan",
                    "text": f"К сожалению, этого недостаточно, {char_name}. Ни один мускул не дрогнул на лице таможенника.",
                },
                {
                    "register": "elf",
                    "text": "Это не моё, нам подкинули — я слышу это каждый день. Пройдемте в камеру досмотра.",
                },
                {
                    "register": "assistant",
                    "text": "Впрочем, если у тебя осталась золотая монета — уважаемая ассистесса с радостью примет её за переброс двадцатого кубика.",
                },
            ]
            post_tool = ("mood", {"mood": "suspense"})
        elif "[SECRET_WHISPER]" in context_text:
            segments = [
                {
                    "register": "narrator",
                    "text": "Пока отряд вдохновенно спорит у сиреневой двери с золотой рамкой на глазке, в тени пирса совершается предельно тихий и подлый маневр.",
                },
                {
                    "register": "gnome",
                    "text": "Караул! Моя прелесть! Кто срезал казенную сургучную печать прямо с пояса?!",
                },
                {
                    "register": "deadpan",
                    "text": "Друзья мои, ваши честные лица прямо сейчас?",
                },
            ]
            post_tool = ("mood", {"mood": "comedy"})
        else:
            step = self._demo_turn_counter % 3
            if step == 1 and player:
                stat = random.choice(["cha", "dex", "wis"])
                dc = random.choice([12, 13, 14])
                segments = [
                    {
                        "register": "narrator",
                        "text": f"Ну что ж, дорогой мой {char_name}. Ты тянешь руку к инспектору через весь стол кончиками пальцев, словно на фреске старых мастеров.",
                    },
                    {
                        "register": "elf",
                        "text": "Секундочку. Вы всерьез полагаете подкупить патруль Цитадели одной монетой и вяленой рыбой?",
                    },
                    {
                        "register": "deadpan",
                        "text": "Кинь, пожалуйста, двадцатый кубик на проверку. Мне просто интересно, чем это закончится.",
                    },
                ]
                post_tool = (
                    "roll",
                    {
                        "playerId": pid,
                        "stat": stat,
                        "dc": dc,
                        "reason": "Сотворение взятки перед инспектором Эльфанаэлом",
                    },
                )
            elif step == 2:
                segments = [
                    {
                        "register": "narrator",
                        "text": "В темном сводчатом окне будки из мрака проступают четыре бледных эльфийских лица, выстроенные идеальным ромбом.",
                    },
                    {
                        "register": "elf",
                        "text": "У вас есть что-нибудь запрещенное в телеге? Сверьтесь с нашим перечнем.",
                    },
                    {
                        "register": "assistant",
                        "text": f"Уважаемая ассистесса, вынесите, пожалуйста, список запрещённых товаров. {char_name}, под какой пункт прячете бочонок?",
                    },
                ]
                post_tool = ("handout", {"handoutId": "handout_customs_01"})
            else:
                segments = [
                    {
                        "register": "narrator",
                        "text": "На стойке КПП желтый пес в котелке невозмутимо пьет чай рядом с горящей свечой, а из-под капусты на вашей телеге раздается предательское бульканье.",
                    },
                    {
                        "register": "boss",
                        "text": "Скажи моё имя, торговец... и открой этот бочонок.",
                    },
                    {
                        "register": "assistant",
                        "text": f"Уважаемая ассистесса, дайте, пожалуйста, {char_name} золотую монету — но я не скажу за что. Ваш ход, герои.",
                    },
                ]
                if pid:
                    post_tool = ("coin", {"playerId": pid, "reason": "От Мастера (он не скажет за что)!"})

        reply = " ".join(s["text"] for s in segments)
        await self._set_actor_status("speaking")

        if post_tool:
            kind, args = post_tool
            if kind == "roll":
                await self.hub.actor_tool_request_dice_roll(
                    player_id=args["playerId"],
                    stat=args["stat"],
                    dc=args["dc"],
                    reason=args["reason"],
                )
            elif kind == "coin":
                await self.hub.actor_tool_award_gold_coin(
                    player_id=args["playerId"],
                    reason=args["reason"],
                )
            elif kind == "handout":
                await self.hub.actor_tool_show_handout(handout_id=args["handoutId"])
            elif kind == "mood":
                await self.hub.actor_tool_set_music_mood(mood=args["mood"])

        # Stream multi-register 24kHz PCM chunks + subtitle deltas exclusively to /table!
        pcm_all = synthesize_demo_voice_pcm(reply, sample_rate=24000, segments=segments)
        chunk_bytes = 9600  # 200ms per chunk at 24kHz 16-bit mono
        words = reply.split()
        total_chunks = max(1, (len(pcm_all) + chunk_bytes - 1) // chunk_bytes)
        words_per_chunk = max(1, math.ceil(len(words) / total_chunks))

        for idx in range(total_chunks):
            if self.hub.state.floor.activeSpeakerId is not None:
                # Interrupted mid-sentence by PTT barge-in!
                await self._set_actor_status("demo_ready")
                return
            slice_pcm = pcm_all[idx * chunk_bytes : (idx + 1) * chunk_bytes]
            first_demo_tts = reply if idx == 0 else None
            first_segments = segments if idx == 0 else None
            await self.hub.stream_gm_audio_to_table(
                slice_pcm,
                sample_rate=24000,
                demo_tts_text=first_demo_tts,
                demo_voice_segments=first_segments,
            )
            w_slice = words[idx * words_per_chunk : (idx + 1) * words_per_chunk]
            if w_slice:
                await self.hub.broadcast_table(
                    {"type": "gm_subtitle_delta", "text": (" " if idx > 0 else "") + " ".join(w_slice)}
                )
            await asyncio.sleep(0.16)

        await self.hub.append_transcript("Мастер", "gm", reply)
        await self._set_actor_status("demo_ready")
