from __future__ import annotations

import random
import time
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MoodType = Literal["tavern", "suspense", "battle", "comedy", "boss", "sad", "finale"]
DirectorLens = Literal["guy_ritchie", "tarantino", "tarantino_impact", "wes_anderson"]
StatKey = Literal["str", "dex", "con", "int", "wis", "cha"]
AdvantageMode = Literal["normal", "advantage", "disadvantage"]
ToxicityLevel = Literal["soft", "standard", "trash"]
FloorMode = Literal["hard_lock", "soft_takeover", "open_table"]
ActorStatus = Literal["connecting", "listening", "speaking", "paused", "demo_ready", "reconnecting"]
ActorVoiceName = Literal["Charon", "Orus", "Fenrir", "Puck"]


STAT_LABELS_RU: dict[str, str] = {
    "str": "Сила",
    "dex": "Ловкость",
    "con": "Телосложение",
    "int": "Интеллект",
    "wis": "Мудрость",
    "cha": "Харизма",
}


class MapEntity(BaseModel):
    id: str
    type: Literal["player", "enemy", "npc", "prop"] = "player"
    name: str | None = None
    hp: int | None = None
    maxHp: int | None = None
    x: float = 50.0
    y: float = 50.0


class MapGrid(BaseModel):
    enabled: bool = True
    mapImageUrl: str | None = None
    entities: list[MapEntity] = Field(default_factory=list)


class HandoutCard(BaseModel):
    id: str
    title: str
    bodyText: str
    imageUrl: str | None = None
    homageTitle: str = ""
    easterEggs: list[str] = Field(default_factory=list)
    createdAt: float = Field(default_factory=time.time)


class SceneCameraShot(BaseModel):
    id: str
    lens: DirectorLens
    label: str
    imageUrl: str
    homageTitle: str = ""
    easterEggs: list[str] = Field(default_factory=list)


class SceneState(BaseModel):
    id: str
    name: str
    description: str
    backgroundImageUrl: str
    activeLens: DirectorLens = "guy_ritchie"
    cameraShots: list[SceneCameraShot] = Field(default_factory=list)
    discoveredEasterEggs: list[str] = Field(default_factory=list)
    mapGrid: MapGrid = Field(default_factory=MapGrid)
    activeHandout: HandoutCard | None = None


class CharacterStats(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    str_: int = Field(default=1, alias="str")
    dex: int = 2
    con: int = 1
    int_: int = Field(default=0, alias="int")
    wis: int = 1
    cha: int = 2

    def get_mod(self, stat: str) -> int:
        key = stat.lower().strip()
        mapping = {
            "str": self.str_,
            "сила": self.str_,
            "dex": self.dex,
            "ловкость": self.dex,
            "con": self.con,
            "телосложение": self.con,
            "int": self.int_,
            "интеллект": self.int_,
            "wis": self.wis,
            "мудрость": self.wis,
            "cha": self.cha,
            "харизма": self.cha,
        }
        return mapping.get(key, 0)


class CharacterAbility(BaseModel):
    id: str
    name: str
    description: str
    charges: int = 2
    maxCharges: int = 2


class PlayerCharacter(BaseModel):
    id: str
    realName: str
    characterName: str
    raceClass: str
    backstory: str
    flaw: str = "Панически боится налоговой инспекции барона"
    vibeTags: list[str] = Field(default_factory=list)
    likenessPhotoPath: str | None = None
    portraitUrl: str
    tokenUrl: str
    hp: int = 30
    maxHp: int = 30
    ac: int = 13
    goldCoins: int = 1
    stats: CharacterStats = Field(default_factory=CharacterStats)
    abilities: list[CharacterAbility] = Field(default_factory=list)
    inventory: list[str] = Field(default_factory=list)
    statusEffects: list[str] = Field(default_factory=list)
    entranceHook: str = ""
    afkReason: str = ""
    status: Literal["active", "afk", "dead"] = "active"
    joinedAt: float = Field(default_factory=time.time)
    lastSeenAt: float = Field(default_factory=time.time)


class MediaJob(BaseModel):
    jobId: str
    type: Literal["image", "handout", "video"]
    status: Literal["generating", "ready", "discarded", "failed"] = "generating"
    prompt: str = ""
    url: str | None = None
    createdAt: float = Field(default_factory=time.time)


class TranscriptEntry(BaseModel):
    id: str = Field(default_factory=lambda: f"tr_{uuid.uuid4().hex[:8]}")
    speaker: str
    role: Literal["player", "gm", "system"]
    text: str
    timestamp: float = Field(default_factory=time.time)


class DiceRollRequest(BaseModel):
    requestId: str = Field(default_factory=lambda: f"rollreq_{uuid.uuid4().hex[:8]}")
    playerId: str
    playerName: str
    stat: StatKey = "dex"
    statLabel: str = "Ловкость"
    dc: int = 12
    advantageMode: AdvantageMode = "normal"
    reason: str = "Проверка на удачу"
    createdAt: float = Field(default_factory=time.time)


class DiceRollResult(BaseModel):
    rollId: str = Field(default_factory=lambda: f"roll_{uuid.uuid4().hex[:8]}")
    requestId: str | None = None
    playerId: str
    characterName: str
    realName: str
    stat: StatKey = "dex"
    statLabel: str = "Ловкость"
    dc: int | None = None
    advantageMode: AdvantageMode = "normal"
    rawRolls: list[int]
    chosenDie: int
    modifier: int
    total: int
    success: bool | None = None
    isCritSuccess: bool = False
    isCritFail: bool = False
    canBurnCoinReroll: bool = False
    usedGoldCoin: bool = False
    reason: str = "Свободный бросок d20"
    timestamp: float = Field(default_factory=time.time)


class FloorControlState(BaseModel):
    activeSpeakerId: str | None = None
    activeCharacterName: str | None = None
    activeRealName: str | None = None
    lockedSince: float | None = None
    musicDucked: bool = False


class HostSettings(BaseModel):
    toxicityLevel: ToxicityLevel = "standard"
    floorMode: FloorMode = "hard_lock"
    masterPaused: bool = False
    voiceVolume: float = 1.0
    musicVolume: float = 0.45
    actorVoice: ActorVoiceName = "Charon"
    affectiveDialog: bool = True
    forceDemoMode: bool = False
    afkTimeoutMinutes: int = 20
    maxCutscenesPerSession: int = 4
    minSceneImageIntervalSec: int = 60


class ActorRuntimeInfo(BaseModel):
    status: ActorStatus = "connecting"
    mode: Literal["gemini_live", "demo_fallback"] = "gemini_live"
    model: str = "gemini-4-live"
    sessionAgeSec: int = 0
    reconnectCount: int = 0
    statusNote: str = ""


class GameState(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    campaignId: str = "camp_001"
    title: str = "Пропавший самогон барона"
    artStyleAnchor: str = (
        "Authentic 2D hand-drawn cartoon & digital animation art in the exact style of 'Podzemelya Chiken Karri' "
        "(Vsevolod Fedorov & Katya Gandrabura) generated with gemini-nano-banana-3: portraits feature grotesque "
        "humorous cartoon anatomy, thick bold black outer ink outlines, and smooth soft airbrushed shading on a "
        "warm golden-brown woven burlap sackcloth backdrop; widescreen 2.35:1 scenes use simple broad 2D animation "
        "shapes, warm amber fire/lantern glow against deep wine-brown dusk shadows, and blurred foreground framing; "
        "handouts use monochrome sepia stipple/charcoal grain; battlemaps use minimalist top-down VTT grey stone walls"
    )
    episodeNumber: int = 1
    phase: Literal["lobby", "intro", "playing", "cutscene", "finale"] = "playing"
    mood: MoodType = "tavern"
    currentScene: SceneState
    players: list[PlayerCharacter] = Field(default_factory=list)
    handoutHistory: list[HandoutCard] = Field(default_factory=list)
    pendingMediaJobs: list[MediaJob] = Field(default_factory=list)
    narrativeSummary: str = ""
    recentTranscript: list[TranscriptEntry] = Field(default_factory=list)

    # Live runtime fields synchronized across /table and /play
    activeDiceRequest: DiceRollRequest | None = None
    lastDiceResult: DiceRollResult | None = None
    floor: FloorControlState = Field(default_factory=FloorControlState)
    hostSettings: HostSettings = Field(default_factory=HostSettings)
    actor: ActorRuntimeInfo = Field(default_factory=ActorRuntimeInfo)


class JoinPlayerPayload(BaseModel):
    playerId: str | None = None
    realName: str = Field(default="Гость", min_length=1, max_length=40)
    characterName: str = Field(default="", max_length=50)
    vibeTags: list[str] = Field(default_factory=list)
    selfieDataUrl: str | None = None
    regenerate: bool = False


class HostSettingsPatch(BaseModel):
    toxicityLevel: ToxicityLevel | None = None
    floorMode: FloorMode | None = None
    masterPaused: bool | None = None
    voiceVolume: float | None = None
    musicVolume: float | None = None
    actorVoice: ActorVoiceName | None = None
    affectiveDialog: bool | None = None
    forceDemoMode: bool | None = None
    afkTimeoutMinutes: int | None = None
    geminiApiKey: str | None = None


def resolve_d20_roll(
    player: PlayerCharacter,
    stat: StatKey = "dex",
    dc: int | None = None,
    advantage_mode: AdvantageMode = "normal",
    reason: str = "Бросок d20",
    request_id: str | None = None,
    used_gold_coin: bool = False,
    forced_rolls: list[int] | None = None,
) -> DiceRollResult:
    """Execute a ПЧК-d20 roll with advantage/disadvantage, nat 20/1, and Gold Coin reroll eligibility."""
    roll_count = 2 if advantage_mode in ("advantage", "disadvantage") else 1
    if forced_rolls:
        raw = forced_rolls[:roll_count]
    else:
        raw = [random.randint(1, 20) for _ in range(roll_count)]

    if advantage_mode == "advantage":
        chosen = max(raw)
    elif advantage_mode == "disadvantage":
        chosen = min(raw)
    else:
        chosen = raw[0]

    mod = player.stats.get_mod(stat)
    total = chosen + mod
    is_crit_success = chosen == 20
    is_crit_fail = chosen == 1

    if dc is not None:
        if is_crit_success:
            success = True
        elif is_crit_fail:
            success = False
        else:
            success = total >= dc
    else:
        success = None

    # PRD §2.3: Игрок может сжечь монету, чтобы перебросить неудачный d20 (кроме критической единицы)
    failed_or_low = (success is False) if dc is not None else (chosen < 10)
    can_burn_coin = (
        not is_crit_fail
        and not is_crit_success
        and not used_gold_coin
        and player.goldCoins > 0
        and failed_or_low
    )

    return DiceRollResult(
        requestId=request_id,
        playerId=player.id,
        characterName=player.characterName,
        realName=player.realName,
        stat=stat,
        statLabel=STAT_LABELS_RU.get(stat, stat.upper()),
        dc=dc,
        advantageMode=advantage_mode,
        rawRolls=raw,
        chosenDie=chosen,
        modifier=mod,
        total=total,
        success=success,
        isCritSuccess=is_crit_success,
        isCritFail=is_crit_fail,
        canBurnCoinReroll=can_burn_coin,
        usedGoldCoin=used_gold_coin,
        reason=reason,
    )
