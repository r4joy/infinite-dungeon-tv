from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .config import settings
from .models import PlayerCharacter

if TYPE_CHECKING:
    from .campaign_store import CampaignStore
    from .hub import DungeonHub

logger = logging.getLogger("dungeon.showcase")


class AutomatedShowcaseRunner:
    """
    Runs an 8-beat fully voiced tabletop playtest ('Мастер в стиле А. Бреганова + 3 Игрока + Ассистесса')
    synchronized across /table and /play:
      - Spawns 3 distinct heroes (Витя Мамонтов, Архимаг Валера, Сэр Душнислав)
      - Alternates Master registers (Летописец, Эльфанаэль, Вежливый Покерфейс, Гном Кукан Лама,
        «Уважаемая ассистесса...», Древний Бас) with live Player PTT Floor Locks & 60% music ducking
      - Triggers real d20 checks (Crit 1 -> Tarantino cut, Nat 20 -> Kill Bill × Matrix impact cut)
      - Discovers Law #0 Pop-Culture Easter eggs (+1 Gold Coin) and pops open the Vitruvian Goblin handout.
    """

    def __init__(self, hub: DungeonHub, store: CampaignStore) -> None:
        self.hub = hub
        self.store = store
        self._task: asyncio.Task[None] | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def load_manifest(self) -> list[dict[str, Any]]:
        manifest_path: Path = settings.media_dir / "showcase" / "manifest.json"
        if not manifest_path.exists():
            return []
        return json.loads(manifest_path.read_text(encoding="utf-8"))

    async def start(self) -> dict[str, Any]:
        await self.stop(silent=True)
        beats = self.load_manifest()
        if not beats:
            return {"status": "missing_manifest", "beats": 0}
        self._task = asyncio.create_task(self._run_loop(beats))
        return {"status": "started", "beats": len(beats)}

    async def stop(self, silent: bool = False) -> dict[str, Any]:
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        self.hub.showcase_active = False
        self.hub.state.floor.activeSpeakerId = None
        self.hub.state.floor.activeCharacterName = None
        self.hub.state.floor.activeRealName = None
        self.hub.state.floor.musicDucked = False
        self.hub.state.actor.status = "listening"
        self.store.save()
        if not silent:
            await self.hub.broadcast_all({"type": "showcase_status", "active": False})
            await self.hub.broadcast_state()
        return {"status": "stopped"}

    def _ensure_cast(self) -> dict[str, PlayerCharacter]:
        """Ensure the 3 canonical playtest heroes are seated at the table."""
        specs = [
            ("vitya", "p_show_vitya", "Рома", "Витя Мамонтов", ["Следопыт с паразитом"]),
            ("valera", "p_show_valera", "Саша", "Архимаг Валера", ["Алкаш-маг"]),
            ("paladin", "p_show_paladin", "Антон", "Сэр Душнислав", ["Душный паладин"]),
        ]
        cast: dict[str, PlayerCharacter] = {}
        for key, pid, real_name, char_name, tags in specs:
            existing = next(
                (
                    p
                    for p in self.hub.state.players
                    if p.id == pid or p.characterName.lower() == char_name.lower()
                ),
                None,
            )
            if existing:
                existing.status = "active"
                for ab in existing.abilities:
                    ab.charges = ab.maxCharges
                cast[key] = existing
            else:
                player, _ = self.store.upsert_player(
                    real_name=real_name,
                    character_name=char_name,
                    vibe_tags=tags,
                    player_id=pid,
                )
                cast[key] = player
        # Reset transient showcase state so re-running the showcase always shows coin & handout animations cleanly
        self.hub.state.currentScene.activeHandout = None
        self.hub.state.activeDiceRequest = None
        self.hub.state.currentScene.discoveredEasterEggs = [
            e
            for e in self.hub.state.currentScene.discoveredEasterEggs
            if "Во все тяжкие" not in e and "Женщина орёт на кота" not in e
        ]
        self.store.save()
        return cast

    async def _set_player_ptt(self, player: PlayerCharacter | None) -> None:
        if player:
            self.hub.state.floor.activeSpeakerId = player.id
            self.hub.state.floor.activeCharacterName = player.characterName
            self.hub.state.floor.activeRealName = player.realName
            self.hub.state.floor.musicDucked = True
            self.hub.state.actor.status = "listening"
        else:
            self.hub.state.floor.activeSpeakerId = None
            self.hub.state.floor.activeCharacterName = None
            self.hub.state.floor.activeRealName = None
            self.hub.state.floor.musicDucked = False
            self.hub.state.actor.status = "speaking"

        await self.hub.broadcast_all(
            {
                "type": "floor_updated",
                "floor": self.hub.state.floor.model_dump(),
            }
        )
        await self.hub.broadcast_all(
            {
                "type": "actor_status",
                "actor": self.hub.state.actor.model_dump(),
            }
        )

    async def _run_loop(self, beats: list[dict[str, Any]]) -> None:
        self.hub.showcase_active = True
        try:
            cast = self._ensure_cast()
            await self.hub.actor_tool_set_music_mood("tavern")
            await self.hub.broadcast_state()
            await self.hub.broadcast_all(
                {"type": "showcase_status", "active": True, "totalBeats": len(beats)}
            )

            for idx, beat in enumerate(beats):
                role = beat.get("role", "gm")
                pkey = beat.get("playerKey")
                player = cast.get(pkey) if pkey else None
                camera = beat.get("camera")
                action = beat.get("action")

                if camera:
                    await self.hub.actor_tool_set_director_camera(
                        camera,
                        reason=f"Авто-прогон: {beat.get('registerLabel', '')}",
                    )

                if role == "player" and player:
                    await self._set_player_ptt(player)
                elif role == "player_and_gm" and player:
                    # Start beat with Player PTT active, then switch to Master mid-beat
                    await self._set_player_ptt(player)
                else:
                    await self._set_player_ptt(None)

                # Trigger synchronized tabletop UI choreography for this beat
                if action == "request_roll_vitya":
                    await self.hub.actor_tool_request_dice_roll(
                        player_id=cast["vitya"].id,
                        stat="cha",
                        dc=14,
                        advantage_mode="normal",
                        reason="Убеждение инспектора Эльфанаэля («Диетическая капуста сиротам»)",
                    )
                elif action == "roll_crit_1":
                    await self.hub.actor_tool_set_music_mood("suspense")
                    await self.hub.handle_player_roll(
                        player_id=cast["vitya"].id,
                        stat="cha",
                        forced_rolls=[1],
                    )
                elif action == "show_handout":
                    await self.hub.actor_tool_set_music_mood("comedy")
                elif action == "crit_20_climax":
                    self.hub.state.currentScene.activeHandout = None
                    await self.hub.broadcast_state()

                # Append transcript & broadcast audio beat to /table speakers
                await self.hub.append_transcript(
                    speaker=str(beat.get("speaker", "Мастер")),
                    role="player" if role == "player" else "gm",
                    text=str(beat.get("text", "")),
                )
                await self.hub.broadcast_table(
                    {
                        "type": "showcase_audio_beat",
                        "beatIndex": idx,
                        "totalBeats": len(beats),
                        "beat": beat,
                    }
                )

                dur = float(beat.get("durationSec", 10.0))
                exact_split = beat.get("playerSplitSec")
                if action == "spot_egg_valera":
                    coin_cue = min(10.9, dur * 0.68)
                    await asyncio.sleep(coin_cue)
                    await self.hub.handle_spot_easter_egg(
                        player_id=cast["valera"].id,
                        guess_text="синие кристаллы Во все тяжкие Хайзенберг",
                    )
                    await asyncio.sleep(max(0.5, dur - coin_cue + 0.35))
                elif action == "show_handout" and role == "player_and_gm":
                    split = float(exact_split) if exact_split else min(7.2, dur * 0.4)
                    await asyncio.sleep(split)
                    await self._set_player_ptt(None)
                    handout_wait = max(0.5, dur - split - 4.2)
                    await asyncio.sleep(handout_wait)
                    await self.hub.actor_tool_show_handout("handout_customs_01")
                    await asyncio.sleep(4.55)
                elif action == "crit_20_climax" and role == "player_and_gm":
                    split = float(exact_split) if exact_split else min(7.0, dur * 0.35)
                    await asyncio.sleep(split)
                    await self._set_player_ptt(None)
                    await self.hub.actor_tool_set_music_mood("finale")
                    await self.hub.handle_use_ability(cast["vitya"].id, "ab_slap")
                    await self.hub.handle_player_roll(
                        player_id=cast["vitya"].id,
                        stat="dex",
                        advantage_mode="advantage",
                        forced_rolls=[7, 20],
                    )
                    await asyncio.sleep(max(0.5, dur - split + 0.35))
                else:
                    await asyncio.sleep(dur + 0.35)

            # Wrap up showcase cleanly
            await self._set_player_ptt(None)
            self.hub.state.actor.status = "listening"
            self.store.save()
            await self.hub.broadcast_all({"type": "showcase_status", "active": False, "completed": True})
            await self.hub.broadcast_state()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Showcase loop error: %s", exc)
        finally:
            self.hub.showcase_active = False
