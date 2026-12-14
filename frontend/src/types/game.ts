export type MoodType = 'tavern' | 'suspense' | 'battle' | 'comedy' | 'boss' | 'sad' | 'finale'
export type DirectorLens = 'guy_ritchie' | 'tarantino' | 'tarantino_impact' | 'wes_anderson'
export type StatKey = 'str' | 'dex' | 'con' | 'int' | 'wis' | 'cha'
export type AdvantageMode = 'normal' | 'advantage' | 'disadvantage'
export type ToxicityLevel = 'soft' | 'standard' | 'trash'
export type FloorMode = 'hard_lock' | 'soft_takeover' | 'open_table'
export type ActorStatus = 'connecting' | 'listening' | 'speaking' | 'paused' | 'demo_ready' | 'reconnecting'

export interface MapEntity {
  id: string
  type: 'player' | 'enemy' | 'npc' | 'prop'
  name?: string | null
  hp?: number | null
  maxHp?: number | null
  x: number
  y: number
}

export interface MapGrid {
  enabled: boolean
  mapImageUrl?: string | null
  entities: MapEntity[]
}

export interface HandoutCard {
  id: string
  title: string
  bodyText: string
  imageUrl?: string | null
  homageTitle?: string
  easterEggs?: string[]
  createdAt: number
}

export interface SceneCameraShot {
  id: string
  lens: DirectorLens
  label: string
  imageUrl: string
  homageTitle?: string
  easterEggs?: string[]
}

export interface SceneState {
  id: string
  name: string
  description: string
  backgroundImageUrl: string
  activeLens?: DirectorLens
  cameraShots?: SceneCameraShot[]
  discoveredEasterEggs?: string[]
  mapGrid: MapGrid
  activeHandout?: HandoutCard | null
}

export interface CharacterStats {
  str: number
  dex: number
  con: number
  int: number
  wis: number
  cha: number
}

export interface CharacterAbility {
  id: string
  name: string
  description: string
  charges: number
  maxCharges: number
}

export interface PlayerCharacter {
  id: string
  realName: string
  characterName: string
  raceClass: string
  backstory: string
  flaw: string
  vibeTags: string[]
  likenessPhotoPath?: string | null
  portraitUrl: string
  tokenUrl: string
  hp: number
  maxHp: number
  ac: number
  goldCoins: number
  stats: CharacterStats
  abilities: CharacterAbility[]
  inventory: string[]
  statusEffects: string[]
  entranceHook?: string
  afkReason?: string
  status: 'active' | 'afk' | 'dead'
}

export interface PendingOnboardingJob {
  jobId: string
  realName: string
  characterName: string
  hasSelfie: boolean
  startedAt: number
}

export interface TranscriptEntry {
  id: string
  speaker: string
  role: 'player' | 'gm' | 'system'
  text: string
  timestamp: number
}

export interface DiceRollRequest {
  requestId: string
  playerId: string
  playerName: string
  stat: StatKey
  statLabel: string
  dc: number
  advantageMode: AdvantageMode
  reason: string
  createdAt: number
}

export interface DiceRollResult {
  rollId: string
  requestId?: string | null
  playerId: string
  characterName: string
  realName: string
  stat: StatKey
  statLabel: string
  dc?: number | null
  advantageMode: AdvantageMode
  rawRolls: number[]
  chosenDie: number
  modifier: number
  total: number
  success?: boolean | null
  isCritSuccess: boolean
  isCritFail: boolean
  canBurnCoinReroll: boolean
  usedGoldCoin: boolean
  reason: string
  timestamp: number
}

export interface FloorControlState {
  activeSpeakerId?: string | null
  activeCharacterName?: string | null
  activeRealName?: string | null
  lockedSince?: number | null
  musicDucked: boolean
}

export type ActorVoiceName = 'Charon' | 'Orus' | 'Fenrir' | 'Puck'

export interface DemoVoiceSegment {
  register: 'narrator' | 'deadpan' | 'assistant' | 'elf' | 'gnome' | 'boss'
  text: string
}

export interface HostSettings {
  toxicityLevel: ToxicityLevel
  floorMode: FloorMode
  masterPaused: boolean
  voiceVolume: number
  musicVolume: number
  actorVoice?: ActorVoiceName
  affectiveDialog?: boolean
  forceDemoMode: boolean
  afkTimeoutMinutes?: number
  maxCutscenesPerSession: number
  minSceneImageIntervalSec: number
}

export interface ActorRuntimeInfo {
  status: ActorStatus
  mode: 'gemini_live' | 'demo_fallback'
  model: string
  sessionAgeSec: number
  reconnectCount: number
  statusNote: string
}

export interface GameState {
  campaignId: string
  title: string
  artStyleAnchor: string
  episodeNumber: number
  phase: 'lobby' | 'intro' | 'playing' | 'cutscene' | 'finale'
  mood: MoodType
  currentScene: SceneState
  players: PlayerCharacter[]
  handoutHistory: HandoutCard[]
  narrativeSummary: string
  recentTranscript: TranscriptEntry[]
  activeDiceRequest?: DiceRollRequest | null
  lastDiceResult?: DiceRollResult | null
  floor: FloorControlState
  hostSettings: HostSettings
  actor: ActorRuntimeInfo
}

export interface ArchetypePreset {
  tag: string
  defaultName: string
  raceClass: string
  portraitUrl: string
}

export interface NetworkInfo {
  lanIp: string
  port: number
  httpsEnabled: boolean
  joinUrl: string
  browserOriginJoinUrl: string
  caCertDownloadUrl: string
  archetypes: ArchetypePreset[]
}

export const STAT_META: Record<StatKey, { short: string; label: string }> = {
  str: { short: 'СИЛ', label: 'Сила' },
  dex: { short: 'ЛОВ', label: 'Ловкость' },
  con: { short: 'ТЕЛ', label: 'Телосложение' },
  int: { short: 'ИНТ', label: 'Интеллект' },
  wis: { short: 'МУД', label: 'Мудрость' },
  cha: { short: 'ХАР', label: 'Харизма' },
}
