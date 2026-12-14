from __future__ import annotations

import asyncio
import base64
import json
import logging
import time
from typing import Any, Protocol

from fastapi import WebSocket

from .campaign_store import CampaignStore
from .character_forge import AFK_EXCUSES_RU
from .models import (
    AdvantageMode,
    DiceRollRequest,
    DiceRollResult,
    GameState,
    MoodType,
    PlayerCharacter,
    STAT_LABELS_RU,
    StatKey,
    TranscriptEntry,
    resolve_d20_roll,
)

logger = logging.getLogger("dungeon.hub")


class ActorController(Protocol):
    async def start(self) -> None: ...
    async def stop(self) -> None: ...
    async def on_ptt_start(self, player: PlayerCharacter) -> None: ...
    async def on_ptt_audio(self, player: PlayerCharacter, pcm_16k_bytes: bytes) -> None: ...
    async def on_ptt_end(self, player: PlayerCharacter) -> None: ...
    async def inject_turn_text(self, text: str, trigger_reply: bool = True) -> None: ...
    async def push_context_update(self) -> None: ...
    async def apply_runtime_settings(self, api_key: str | None = None, force_demo: bool | None = None) -> None: ...


class DungeonHub:
    """
    Real-time coordinator for /table (TV/PC screens & speakers) and /play (mobile controllers).

    Guarantees:
    - Audio isolation: GM voice PCM streams ONLY to /table connections, never to /play phones.
    - Floor Control mutex: Prevents overlapping PTT collisions across phones (hard_lock by default).
    - Auto-ducking & Barge-in: Pressing PTT immediately notifies /table to cut GM voice buffer
      and duck music volume by 60%.
    """

    def __init__(self, store: CampaignStore) -> None:
        self.store = store
        self.table_clients: set[WebSocket] = set()
        self.player_clients: dict[str, set[WebSocket]] = {}
        self.actor: ActorController | None = None
        self._floor_lock = asyncio.Lock()
        self._ptt_watchdog_task: asyncio.Task[None] | None = None
        self._afk_watchdog_task: asyncio.Task[None] | None = None
        self.pending_joins: dict[str, dict[str, Any]] = {}
        self.showcase_active: bool = False

    @property
    def state(self) -> GameState:
        return self.store.state

    def attach_actor(self, actor: ActorController) -> None:
        self.actor = actor

    # -------------------------------------------------------------------------
    # WebSocket Connection Lifecycle
    # -------------------------------------------------------------------------
    async def connect_table(self, ws: WebSocket) -> None:
        await ws.accept()
        self.table_clients.add(ws)
        await self._send_json(ws, {"type": "state_sync", "state": self.state.model_dump(by_alias=True)})

    async def disconnect_table(self, ws: WebSocket) -> None:
        self.table_clients.discard(ws)

    async def connect_player(self, player_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self.player_clients.setdefault(player_id, set()).add(ws)
        player = self.get_player(player_id)
        if player:
            player.lastSeenAt = time.time()
            if player.status == "afk":
                player.status = "active"
                self.store.save()
                await self.broadcast_state()
        await self._send_json(ws, {"type": "state_sync", "state": self.state.model_dump(by_alias=True)})

    async def disconnect_player(self, player_id: str, ws: WebSocket) -> None:
        sockets = self.player_clients.get(player_id)
        if sockets:
            sockets.discard(ws)
            if not sockets:
                self.player_clients.pop(player_id, None)
                # Safety: if disconnecting player held PTT floor lock, release immediately!
                if self.state.floor.activeSpeakerId == player_id:
                    await self.release_ptt(player_id, reason="disconnect")

    def get_player(self, player_id: str) -> PlayerCharacter | None:
        for p in self.state.players:
            if p.id == player_id:
                return p
        return None

    # -------------------------------------------------------------------------
    # Broadcasting Helpers (Strict Audio Isolation!)
    # -------------------------------------------------------------------------
    async def _send_json(self, ws: WebSocket, payload: dict[str, Any]) -> bool:
        try:
            await ws.send_text(json.dumps(payload, ensure_ascii=False))
            return True
        except Exception:
            return False

    async def broadcast_table(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self.table_clients):
            ok = await self._send_json(ws, payload)
            if not ok:
                dead.append(ws)
        for ws in dead:
            self.table_clients.discard(ws)

    async def broadcast_players(self, payload: dict[str, Any], only_player_id: str | None = None) -> None:
        targets = (
            {only_player_id: self.player_clients.get(only_player_id, set())}
            if only_player_id
            else self.player_clients
        )
        for pid, sockets in list(targets.items()):
            dead: list[WebSocket] = []
            for ws in list(sockets):
                ok = await self._send_json(ws, payload)
                if not ok:
                    dead.append(ws)
            for ws in dead:
                sockets.discard(ws)

    async def broadcast_all(self, payload: dict[str, Any]) -> None:
        await asyncio.gather(
            self.broadcast_table(payload),
            self.broadcast_players(payload),
        )

    async def broadcast_state(self) -> None:
        await self.broadcast_all({"type": "state_sync", "state": self.state.model_dump(by_alias=True)})

    async def stream_gm_audio_to_table(
        self,
        pcm_24k_bytes: bytes,
        sample_rate: int = 24000,
        demo_tts_text: str | None = None,
        demo_voice_segments: list[dict[str, str]] | None = None,
    ) -> None:
        """
        Send GM PCM audio EXCLUSIVELY to /table screens (PC/TV speakers).
        NEVER sent to /play mobile phones to prevent acoustic echo & feedback loops.
        """
        if self.state.hostSettings.masterPaused:
            return
        b64 = base64.b64encode(pcm_24k_bytes).decode("ascii")
        payload: dict[str, Any] = {
            "type": "gm_audio_chunk",
            "pcmBase64": b64,
            "sampleRate": sample_rate,
        }
        if demo_tts_text:
            payload["demoTtsText"] = demo_tts_text
        if demo_voice_segments:
            payload["demoVoiceSegments"] = demo_voice_segments
        await self.broadcast_table(payload)

    # -------------------------------------------------------------------------
    # Push-To-Talk (PTT) & Floor Control Mutex
    # -------------------------------------------------------------------------
    async def request_ptt(self, player_id: str) -> bool:
        player = self.get_player(player_id)
        if not player:
            return False
        player.lastSeenAt = time.time()

        async with self._floor_lock:
            current_speaker_id = self.state.floor.activeSpeakerId
            floor_mode = self.state.hostSettings.floorMode

            if current_speaker_id and current_speaker_id != player_id:
                if floor_mode == "hard_lock":
                    await self.broadcast_players(
                        {
                            "type": "floor_denied",
                            "activeSpeakerId": current_speaker_id,
                            "activeCharacterName": self.state.floor.activeCharacterName or "Другой герой",
                            "vibrateMs": 120,
                        },
                        only_player_id=player_id,
                    )
                    return False
                elif floor_mode == "soft_takeover":
                    prev_player = self.get_player(current_speaker_id)
                    if prev_player and self.actor:
                        await self.actor.on_ptt_end(prev_player)
                    await self.broadcast_players(
                        {
                            "type": "floor_preempted",
                            "byCharacterName": player.characterName,
                        },
                        only_player_id=current_speaker_id,
                    )

            self.state.floor.activeSpeakerId = player.id
            self.state.floor.activeCharacterName = player.characterName
            self.state.floor.activeRealName = player.realName
            self.state.floor.lockedSince = time.time()
            self.state.floor.musicDucked = True

        # Barge-in on TV speakers & duck background music by 60%
        await self.broadcast_table(
            {
                "type": "gm_barge_in",
                "speakerId": player.id,
                "characterName": player.characterName,
                "duckMusicRatio": 0.4,  # 60% reduction
            }
        )
        await self.broadcast_all(
            {
                "type": "floor_updated",
                "floor": self.state.floor.model_dump(),
            }
        )

        if self.actor and not self.state.hostSettings.masterPaused:
            await self.actor.on_ptt_start(player)

        self._schedule_ptt_watchdog(player.id)
        return True

    def _schedule_ptt_watchdog(self, player_id: str) -> None:
        if self._ptt_watchdog_task and not self._ptt_watchdog_task.done():
            self._ptt_watchdog_task.cancel()

        async def _watchdog() -> None:
            await asyncio.sleep(45.0)
            if self.state.floor.activeSpeakerId == player_id:
                await self.release_ptt(player_id, reason="timeout")

        self._ptt_watchdog_task = asyncio.create_task(_watchdog())

    async def forward_ptt_audio(self, player_id: str, pcm_16k_bytes: bytes) -> None:
        floor_mode = self.state.hostSettings.floorMode
        if floor_mode != "open_table" and self.state.floor.activeSpeakerId != player_id:
            return
        player = self.get_player(player_id)
        if not player or not self.actor or self.state.hostSettings.masterPaused:
            return
        await self.actor.on_ptt_audio(player, pcm_16k_bytes)

    async def release_ptt(self, player_id: str, reason: str = "release") -> None:
        player = self.get_player(player_id)
        async with self._floor_lock:
            if self.state.floor.activeSpeakerId != player_id:
                return
            self.state.floor.activeSpeakerId = None
            self.state.floor.activeCharacterName = None
            self.state.floor.activeRealName = None
            self.state.floor.lockedSince = None
            self.state.floor.musicDucked = False

        if self._ptt_watchdog_task and not self._ptt_watchdog_task.done():
            self._ptt_watchdog_task.cancel()

        await self.broadcast_all(
            {
                "type": "floor_updated",
                "floor": self.state.floor.model_dump(),
                "reason": reason,
            }
        )
        if player and self.actor and not self.state.hostSettings.masterPaused:
            await self.actor.on_ptt_end(player)

    # -------------------------------------------------------------------------
    # Transcript, Dice Rolls, Gold Coins, Whispers & Actor Tool Callbacks
    # -------------------------------------------------------------------------
    async def append_transcript(self, speaker: str, role: str, text: str) -> None:
        clean = text.strip()
        if not clean:
            return
        entry = TranscriptEntry(speaker=speaker, role=role, text=clean)  # type: ignore[arg-type]
        self.state.recentTranscript.append(entry)
        if len(self.state.recentTranscript) > 40:
            self.state.recentTranscript = self.state.recentTranscript[-40:]
        self.store.save()
        await self.broadcast_all({"type": "transcript_entry", "entry": entry.model_dump()})

    async def handle_player_text_utterance(self, player_id: str, text: str) -> None:
        player = self.get_player(player_id)
        if not player or not text.strip():
            return
        await self.append_transcript(f"{player.characterName} ({player.realName})", "player", text.strip())
        if self.actor and not self.state.hostSettings.masterPaused:
            tagged = f"[SPEAKER: {player.characterName} ({player.realName})] {text.strip()}"
            await self.actor.inject_turn_text(tagged, trigger_reply=True)

    async def handle_secret_whisper(self, player_id: str, whisper_text: str) -> None:
        player = self.get_player(player_id)
        if not player or not whisper_text.strip():
            return
        await self.broadcast_players(
            {"type": "whisper_ack", "text": whisper_text.strip()},
            only_player_id=player_id,
        )
        if self.actor and not self.state.hostSettings.masterPaused:
            cue = (
                f"[SECRET_WHISPER] Тайное сообщение от игрока {player.characterName} "
                f"({player.realName}, id={player.id}): «{whisper_text.strip()}». "
                f"Не зачитывай текст дословно — скрытно учти и разыграй последствия!"
            )
            await self.actor.inject_turn_text(cue, trigger_reply=True)

    async def handle_spot_easter_egg(self, player_id: str, guess_text: str) -> dict[str, Any]:
        """
        Match a player's spotted pop-culture Easter egg ('фишечка') against the scene's
        hidden references, mark it discovered, reward a Gold Coin, and notify the Master!
        """
        player = self.get_player(player_id)
        clean_guess = guess_text.strip()
        if not player or len(clean_guess) < 2:
            return {"matched": False, "reason": "empty"}

        # Pool all Easter eggs across active camera shot, other scene shots, and handouts
        active_shot = next(
            (s for s in self.state.currentScene.cameraShots if s.lens == self.state.currentScene.activeLens),
            None,
        )
        candidate_eggs: list[str] = []
        if active_shot:
            candidate_eggs.extend(active_shot.easterEggs)
        for shot in self.state.currentScene.cameraShots:
            for egg in shot.easterEggs:
                if egg not in candidate_eggs:
                    candidate_eggs.append(egg)
        for h in self.state.handoutHistory:
            for egg in h.easterEggs:
                if egg not in candidate_eggs:
                    candidate_eggs.append(egg)

        synonym_hints: dict[str, tuple[str, ...]] = {
            "Сотворение Адама": ("адам", "микеланджел", "пальц", "фреск", "сикстин"),
            "Во все тяжкие": ("тяжк", "хайзенберг", "кристалл", "шляп", "breaking", "мет"),
            "Шрек": ("шрек", "shrek", "туалет", "сортир", "будк", "полумесяц"),
            "Portal": ("portal", "портал куб", "куб", "компаньон", "сердечк", "сердц"),
            "Рик и Морти": ("рик", "морти", "rick", "зелен", "портал"),
            "Криминальное чтиво": ("чтив", "pulp", "тарантин", "ларец", "чемодан", "траволт", "костюм"),
            "Женщина орёт на кота": ("кот", "салат", "мем с котом", "белый кот"),
            "Звёздные войны": ("звездн", "звёздн", "карбонит", "хан соло", "световой меч", "джедай", "star wars"),
            "Изгой": ("уилсон", "wilson", "мяч", "изгой", "ладон"),
            "Сияние": ("сияни", "shining", "джонни", "двер", "стражник в двери"),
            "Bullet-Time": ("матриц", "matrix", "нео", "neo", "ложк", "уклонен", "пул"),
            "Крик": ("крик", "мунк", "scream", "щек"),
            "капсулы выбора": ("красн", "синя", "таблетк", "капсул", "морфеус"),
            "Властелин колец": ("кольц", "властелин", "саурон", "прелесть", "фродо", "lotr"),
            "LEGO": ("лего", "lego", "уточк", "утка", "резинов"),
            "Bohemian Rhapsody": ("queen", "квин", "богем", "рапсод", "фредди", "четыре голов", "ромб"),
            "Друзья": ("друзь", "friends", "рамк", "моник", "сиренев", "глазок"),
            "Твин Пикс": ("твин", "пикс", "twin", "зигзаг", "красные штор", "вигвам"),
            "Abbey Road": ("битлз", "beatles", "abbey", "зебр", "четверо идут"),
            "This Is Fine": ("будапешт", "mendl", "розов", "this is fine", "пес", "собак", "свеч"),
            "Витрувианский": ("витрувиан", "да винчи", "четыре рук", "леонардо"),
            "Zelda": ("зельд", "zelda", "трифорс", "triforce", "треугольник"),
            "Pac-Man": ("пакман", "pac-man", "pacman", "сыр"),
            "Fallout": ("фоллаут", "fallout", "vault", "волт", "значок"),
        }

        lower_guess = clean_guess.lower()
        tokens = [w for w in lower_guess.replace("«", " ").replace("»", " ").split() if len(w) >= 3]

        matched_egg: str | None = None
        for egg in candidate_eggs:
            egg_low = egg.lower()
            if any(tok in egg_low for tok in tokens):
                matched_egg = egg
                break
            for marker, kws in synonym_hints.items():
                if marker.lower() in egg_low and any(kw in lower_guess for kw in kws):
                    matched_egg = egg
                    break
            if matched_egg:
                break

        if not matched_egg:
            await self.broadcast_players(
                {
                    "type": "easter_egg_feedback",
                    "matched": False,
                    "message": "Мастер прищурился: присмотрись к деталям на ТВ повнимательнее (в кадре спрятано 5 отсылок)!",
                },
                only_player_id=player_id,
            )
            return {"matched": False, "reason": "not_recognized"}

        already_found = matched_egg in self.state.currentScene.discoveredEasterEggs
        if not already_found:
            self.state.currentScene.discoveredEasterEggs.append(matched_egg)
            await self.actor_tool_award_gold_coin(
                player_id=player.id,
                reason=f"Найдена пасхалка: {matched_egg.split(' — ')[0]}!",
            )
        else:
            self.store.save()

        await self.broadcast_players(
            {
                "type": "easter_egg_feedback",
                "matched": True,
                "alreadyFound": already_found,
                "egg": matched_egg,
                "message": (
                    f"БИНГО! +1 Золотая монета за культурный код: {matched_egg}"
                    if not already_found
                    else f"Эту фишечку стол уже открыл: {matched_egg}"
                ),
            },
            only_player_id=player_id,
        )
        await self.broadcast_state()

        if not already_found and self.actor and not self.state.hostSettings.masterPaused and not self.showcase_active:
            await self.actor.inject_turn_text(
                f"[EASTER_EGG_SPOTTED] Игрок {player.characterName} ({player.realName}) "
                f"зорко нашел на экране пасхалку: «{matched_egg}» и получил Золотую монету! "
                f"Иронично похвали его культурный багаж в образе!",
                trigger_reply=True,
            )

        return {"matched": True, "alreadyFound": already_found, "egg": matched_egg}

    async def handle_player_roll(
        self,
        player_id: str,
        stat: StatKey | None = None,
        advantage_mode: AdvantageMode | None = None,
        burn_gold_coin: bool = False,
        forced_rolls: list[int] | None = None,
    ) -> DiceRollResult | None:
        player = self.get_player(player_id)
        if not player:
            return None

        active_req = self.state.activeDiceRequest
        prev_result = self.state.lastDiceResult

        if burn_gold_coin:
            # PRD §2.3: Игрок может сжечь монету, чтобы перебросить неудачный d20 (кроме критической единицы)
            if (
                not prev_result
                or prev_result.playerId != player_id
                or prev_result.isCritFail
                or prev_result.usedGoldCoin
                or player.goldCoins <= 0
            ):
                await self.broadcast_players(
                    {
                        "type": "action_error",
                        "message": "Нельзя сжечь Золотую монету (нет монет или выпала критическая единица!).",
                    },
                    only_player_id=player_id,
                )
                return None
            player.goldCoins -= 1
            roll_stat = prev_result.stat
            roll_dc = prev_result.dc
            roll_adv = prev_result.advantageMode
            roll_reason = f"Переброс за Золотую монету: {prev_result.reason}"
            req_id = prev_result.requestId
        elif active_req and active_req.playerId == player_id:
            roll_stat = stat or active_req.stat
            roll_dc = active_req.dc
            roll_adv = advantage_mode or active_req.advantageMode
            roll_reason = active_req.reason
            req_id = active_req.requestId
            self.state.activeDiceRequest = None
        else:
            roll_stat = stat or "dex"
            roll_dc = None
            roll_adv = advantage_mode or "normal"
            roll_reason = f"Проверка ({STAT_LABELS_RU.get(roll_stat, roll_stat)})"
            req_id = None

        result = resolve_d20_roll(
            player=player,
            stat=roll_stat,
            dc=roll_dc,
            advantage_mode=roll_adv,
            reason=roll_reason,
            request_id=req_id,
            used_gold_coin=burn_gold_coin,
            forced_rolls=forced_rolls,
        )
        self.state.lastDiceResult = result
        if result.isCritSuccess:
            await self.actor_tool_set_director_camera("tarantino_impact", broadcast=False)
        elif result.isCritFail:
            await self.actor_tool_set_director_camera("tarantino", broadcast=False)
        self.store.save()

        await self.broadcast_all(
            {
                "type": "dice_rolled",
                "result": result.model_dump(),
                "playerGoldCoins": player.goldCoins,
            }
        )
        await self.broadcast_state()

        # Notify Actor of the dice outcome so GM immediately narrates consequences!
        if self.actor and not self.state.hostSettings.masterPaused and not self.showcase_active:
            verdict = ""
            if result.isCritSuccess:
                verdict = "КРИТИЧЕСКИЙ УСПЕХ (НАТУРАЛЬНАЯ 20)!"
            elif result.isCritFail:
                verdict = "ПОЗОРНАЯ КАТАСТРОФА (КРИТИЧЕСКАЯ 1)!"
            elif result.success is True:
                verdict = f"УСПЕХ против DC {result.dc}!"
            elif result.success is False:
                verdict = f"ПРОВАЛ против DC {result.dc}!"
            coin_note = " (Игрок сжег Золотую монету ради переброса!)" if burn_gold_coin else ""
            msg = (
                f"[SPEAKER: {player.characterName} ({player.realName})] "
                f"[БРОСОК D20{coin_note}] Причина: «{result.reason}». "
                f"Кубик: {result.chosenDie} (броски: {result.rawRolls}) + мод {result.statLabel} ({result.modifier:+d}) "
                f"= ИТОГО {result.total}. {verdict} Опиши результат ярко и в духе ПЧК!"
            )
            await self.actor.inject_turn_text(msg, trigger_reply=True)

        return result

    async def _send_director_cue(self, cue: str, trigger_reply: bool = True) -> None:
        if not self.actor or self.state.hostSettings.masterPaused or self.showcase_active:
            return
        enqueue_fn = getattr(self.actor, "enqueue_director_cue", None)
        if callable(enqueue_fn):
            await enqueue_fn(cue, trigger_reply=trigger_reply)
        else:
            await self.actor.inject_turn_text(cue, trigger_reply=trigger_reply)

    async def announce_onboarding_start(self, job_id: str, real_name: str, character_name: str, has_selfie: bool) -> None:
        self.pending_joins[job_id] = {
            "jobId": job_id,
            "realName": real_name,
            "characterName": character_name,
            "hasSelfie": has_selfie,
            "startedAt": time.time(),
        }
        await self.broadcast_table(
            {
                "type": "onboarding_progress",
                "pending": list(self.pending_joins.values()),
            }
        )

    async def announce_onboarding_end(self, job_id: str) -> None:
        self.pending_joins.pop(job_id, None)
        await self.broadcast_table(
            {
                "type": "onboarding_progress",
                "pending": list(self.pending_joins.values()),
            }
        )

    def start_afk_watchdog(self) -> None:
        if self._afk_watchdog_task and not self._afk_watchdog_task.done():
            return

        async def _loop() -> None:
            while True:
                await asyncio.sleep(30.0)
                try:
                    await self.check_inactive_players()
                except Exception as exc:
                    logger.warning("AFK watchdog check error: %s", exc)

        self._afk_watchdog_task = asyncio.create_task(_loop())

    async def stop_afk_watchdog(self) -> None:
        if self._afk_watchdog_task and not self._afk_watchdog_task.done():
            self._afk_watchdog_task.cancel()
            try:
                await self._afk_watchdog_task
            except asyncio.CancelledError:
                pass
        self._afk_watchdog_task = None

    async def check_inactive_players(
        self,
        timeout_sec: float | None = None,
        now: float | None = None,
    ) -> list[PlayerCharacter]:
        """Mark active players inactive longer than afkTimeoutMinutes (default 20 min) as AFK."""
        if self.showcase_active:
            return []
        current_ts = now if now is not None else time.time()
        limit_sec = (
            timeout_sec
            if timeout_sec is not None
            else max(60.0, float(self.state.hostSettings.afkTimeoutMinutes) * 60.0)
        )
        went_afk: list[PlayerCharacter] = []
        for idx, player in enumerate(self.state.players):
            if player.status == "active" and (current_ts - player.lastSeenAt) >= limit_sec:
                if self.state.floor.activeSpeakerId == player.id:
                    await self.release_ptt(player.id, reason="afk_timeout")
                player.status = "afk"
                player.afkReason = AFK_EXCUSES_RU[idx % len(AFK_EXCUSES_RU)]
                went_afk.append(player)

        if went_afk:
            self.store.save()
            await self.broadcast_state()
            for p in went_afk:
                await self.broadcast_all(
                    {
                        "type": "player_afk_changed",
                        "playerId": p.id,
                        "characterName": p.characterName,
                        "status": "afk",
                        "reason": p.afkReason,
                        "auto": True,
                    }
                )
                cue = (
                    f"[DIRECTOR_CUE: PLAYER_AFK] Герой {p.characterName} ({p.realName}) не подавал признаков жизни "
                    f"и временно выпал из сцены: {p.afkReason}. Коротко и смешно упомяни это при удобном случае."
                )
                await self._send_director_cue(cue, trigger_reply=False)
        return went_afk

    async def handle_use_ability(self, player_id: str, ability_id: str) -> bool:
        player = self.get_player(player_id)
        if not player:
            return False
        player.lastSeenAt = time.time()
        target = next((a for a in player.abilities if a.id == ability_id), None)
        if not target or target.charges <= 0:
            return False
        target.charges -= 1
        await self.actor_tool_set_director_camera("tarantino_impact", broadcast=False)
        self.store.save()
        await self.broadcast_state()
        if self.actor and not self.state.hostSettings.masterPaused and not self.showcase_active:
            await self.actor.inject_turn_text(
                f"[SPEAKER: {player.characterName} ({player.realName})] "
                f"Активирую способность «{target.name}» ({target.description})!",
                trigger_reply=True,
            )
        return True

    async def handle_toggle_afk(self, player_id: str) -> None:
        player = self.get_player(player_id)
        if not player:
            return
        if self.state.floor.activeSpeakerId == player_id:
            await self.release_ptt(player_id, reason="afk")

        if player.status == "afk":
            player.status = "active"
            player.afkReason = ""
            player.lastSeenAt = time.time()
        else:
            player.status = "afk"
            excuse_idx = int(time.time() + len(player.characterName)) % len(AFK_EXCUSES_RU)
            player.afkReason = AFK_EXCUSES_RU[excuse_idx]

        self.store.save()
        await self.broadcast_state()
        await self.broadcast_all(
            {
                "type": "player_afk_changed",
                "playerId": player.id,
                "characterName": player.characterName,
                "status": player.status,
                "reason": player.afkReason,
                "auto": False,
            }
        )
        if player.status == "afk":
            cue = (
                f"[DIRECTOR_CUE: PLAYER_AFK] Герой {player.characterName} ({player.realName}) нажал «Отойти» "
                f"и временно выпадает из сцены: {player.afkReason}. Коротко обыграй это одной ироничной репликой."
            )
            await self._send_director_cue(cue, trigger_reply=True)
        else:
            cue = (
                f"[DIRECTOR_CUE: PLAYER_RETURNED] Герой {player.characterName} ({player.realName}) выбрался обратно "
                f"в сцену и снова в строю!"
            )
            await self._send_director_cue(cue, trigger_reply=False)

    # -------------------------------------------------------------------------
    # Actor NON_BLOCKING Tool Execution Handlers (PRD §5.3)
    # -------------------------------------------------------------------------
    async def actor_tool_request_dice_roll(
        self,
        player_id: str,
        stat: str = "dex",
        dc: int = 12,
        advantage_mode: str = "normal",
        reason: str = "Проверка Мастера",
    ) -> dict[str, Any]:
        player = self.get_player(player_id)
        if not player and self.state.players:
            # Fuzzy fallback by characterName or first active player
            needle = player_id.lower().strip()
            player = next(
                (
                    p
                    for p in self.state.players
                    if needle in p.characterName.lower() or needle in p.realName.lower()
                ),
                self.state.players[0],
            )
        if not player:
            return {"status": "no_active_player"}

        norm_stat: StatKey = stat.lower().strip() if stat.lower().strip() in STAT_LABELS_RU else "dex"  # type: ignore[assignment]
        norm_adv: AdvantageMode = (
            advantage_mode.lower().strip()
            if advantage_mode.lower().strip() in ("normal", "advantage", "disadvantage")
            else "normal"
        )  # type: ignore[assignment]
        req = DiceRollRequest(
            playerId=player.id,
            playerName=player.characterName,
            stat=norm_stat,
            statLabel=STAT_LABELS_RU[norm_stat],
            dc=max(5, min(25, int(dc))),
            advantageMode=norm_adv,
            reason=reason,
        )
        await self.actor_tool_set_director_camera("guy_ritchie", broadcast=False)
        self.state.activeDiceRequest = req
        self.store.save()
        await self.broadcast_all({"type": "dice_roll_requested", "request": req.model_dump()})
        await self.broadcast_state()
        return {"status": "requested", "requestId": req.requestId, "targetPlayer": player.characterName}

    async def actor_tool_award_gold_coin(self, player_id: str, reason: str = "За шикарный отыгрыш!") -> dict[str, Any]:
        player = self.get_player(player_id)
        if not player and self.state.players:
            needle = player_id.lower().strip()
            player = next(
                (
                    p
                    for p in self.state.players
                    if needle in p.characterName.lower() or needle in p.realName.lower()
                ),
                self.state.players[0],
            )
        if not player:
            return {"status": "no_active_player"}

        player.goldCoins += 1
        self.store.save()
        await self.broadcast_all(
            {
                "type": "gold_coin_awarded",
                "playerId": player.id,
                "characterName": player.characterName,
                "goldCoins": player.goldCoins,
                "reason": reason,
            }
        )
        await self.broadcast_state()
        return {"status": "awarded", "characterName": player.characterName, "goldCoins": player.goldCoins}

    async def actor_tool_set_music_mood(self, mood: str) -> dict[str, Any]:
        valid_moods = ("tavern", "suspense", "battle", "comedy", "boss", "sad", "finale")
        chosen: MoodType = mood.lower().strip() if mood.lower().strip() in valid_moods else "tavern"  # type: ignore[assignment]
        self.state.mood = chosen
        # Auto-pair high-danger combat/suspense mood with Tarantino Trunk-POV shot if available
        if chosen in ("battle", "boss"):
            await self.actor_tool_set_director_camera("tarantino", broadcast=False)
        self.store.save()
        await self.broadcast_all({"type": "mood_changed", "mood": chosen})
        await self.broadcast_state()
        return {"status": "mood_set", "mood": chosen}

    async def actor_tool_set_director_camera(
        self, lens: str, reason: str = "", broadcast: bool = True
    ) -> dict[str, Any]:
        norm = lens.lower().strip()
        if norm not in ("guy_ritchie", "tarantino", "tarantino_impact", "wes_anderson"):
            norm = "guy_ritchie"
        self.state.currentScene.activeLens = norm  # type: ignore[assignment]
        matched = next(
            (s for s in self.state.currentScene.cameraShots if s.lens == norm),
            None,
        )
        if matched:
            self.state.currentScene.backgroundImageUrl = matched.imageUrl
        self.store.save()
        if broadcast:
            await self.broadcast_all(
                {
                    "type": "camera_lens_changed",
                    "lens": norm,
                    "backgroundImageUrl": self.state.currentScene.backgroundImageUrl,
                    "reason": reason,
                }
            )
            await self.broadcast_state()
        return {"status": "camera_set", "lens": norm}

    async def actor_tool_show_handout(self, handout_id: str) -> dict[str, Any]:
        card = next((h for h in self.state.handoutHistory if h.id == handout_id), None)
        if not card and self.state.handoutHistory:
            card = self.state.handoutHistory[-1]
        if not card:
            return {"status": "not_found"}
        await self.actor_tool_set_director_camera("wes_anderson", broadcast=False)
        self.state.currentScene.activeHandout = card
        self.store.save()
        await self.broadcast_all({"type": "handout_shown", "handout": card.model_dump()})
        await self.broadcast_state()
        return {"status": "shown", "title": card.title}

    async def actor_tool_trigger_cutscene(self, job_id: str) -> dict[str, Any]:
        job = next((j for j in self.state.pendingMediaJobs if j.jobId == job_id and j.url), None)
        await self.broadcast_table(
            {
                "type": "cutscene_triggered",
                "jobId": job_id,
                "url": job.url if job else None,
            }
        )
        return {"status": "triggered", "jobId": job_id}
