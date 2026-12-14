import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { QRCodeSVG } from 'qrcode.react'
import {
  Coins,
  Compass,
  ExternalLink,
  Map as MapIcon,
  Mic,
  Play,
  QrCode,
  ScrollText,
  Settings,
  Shield,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react'
import { CharacterSheetModal } from '../components/CharacterSheetModal'
import { D20Overlay } from '../components/D20Overlay'
import { HostSettingsDrawer } from '../components/HostSettingsDrawer'
import { TacticalMapModal } from '../components/TacticalMapModal'
import { tableAudio } from '../lib/tableAudioEngine'
import type {
  DiceRollResult,
  GameState,
  HostSettings,
  NetworkInfo,
  PendingOnboardingJob,
  PlayerCharacter,
} from '../types/game'

interface CoinToast {
  id: string
  characterName: string
  reason: string
}

interface ArrivalSpotlight {
  id: string
  player: PlayerCharacter
  entranceHook: string
  hasSelfie: boolean
}

interface AfkToast {
  id: string
  characterName: string
  status: 'active' | 'afk'
  reason: string
}

const MOOD_LABELS_RU: Record<string, string> = {
  tavern: 'Трактир и туман',
  suspense: 'Напряжение',
  battle: 'Бойня!',
  comedy: 'Балаган',
  boss: 'Выход Босса',
  sad: 'Трагедия',
  finale: 'Финал выпуска',
}

interface ShowcaseBeatMeta {
  speaker: string
  registerLabel: string
  beatIndex: number
  totalBeats: number
}

export function TablePage() {
  const [state, setState] = useState<GameState | null>(null)
  const [netInfo, setNetInfo] = useState<NetworkInfo | null>(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [audioUnlocked, setAudioUnlocked] = useState(false)
  const [qrCollapsed, setQrCollapsed] = useState(false)
  const [showMap, setShowMap] = useState(false)
  const [showHostSettings, setShowHostSettings] = useState(false)
  const [showEggRadar, setShowEggRadar] = useState(false)
  const [revealEggSpoilers, setRevealEggSpoilers] = useState(false)
  const [inspectedHeroId, setInspectedHeroId] = useState<string | null>(null)
  const [liveSubtitle, setLiveSubtitle] = useState('')
  const [showcaseActive, setShowcaseActive] = useState(false)
  const [showcaseMeta, setShowcaseMeta] = useState<ShowcaseBeatMeta | null>(null)
  const [visibleDiceResult, setVisibleDiceResult] = useState<DiceRollResult | null>(null)
  const [coinToast, setCoinToast] = useState<CoinToast | null>(null)
  const [pendingOnboardings, setPendingOnboardings] = useState<PendingOnboardingJob[]>([])
  const [arrivalSpotlight, setArrivalSpotlight] = useState<ArrivalSpotlight | null>(null)
  const [afkToast, setAfkToast] = useState<AfkToast | null>(null)

  const wsRef = useRef<WebSocket | null>(null)
  const diceTimerRef = useRef<number | null>(null)
  const arrivalTimerRef = useRef<number | null>(null)

  const handleUnlockAudio = useCallback(async () => {
    const ok = await tableAudio.unlock()
    setAudioUnlocked(ok)
    if (ok && state) {
      tableAudio.setVolumes(state.hostSettings.voiceVolume, state.hostSettings.musicVolume)
      tableAudio.setMood(state.mood)
    }
  }, [state])

  useEffect(() => {
    document.title = 'Infinite Dungeon TV — Главный экран стола'
    fetch('/api/network-info')
      .then((r) => r.json())
      .then((info: NetworkInfo) => setNetInfo(info))
      .catch(() => {})
  }, [])

  useEffect(() => {
    let cancelled = false
    let reconnectTimer: number | null = null

    const connect = () => {
      if (cancelled) return
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/table`)
      wsRef.current = ws

      ws.onopen = () => setWsConnected(true)

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data)
          switch (msg.type) {
            case 'state_sync': {
              const nextState = msg.state as GameState
              setState(nextState)
              tableAudio.setVolumes(
                nextState.hostSettings.voiceVolume,
                nextState.hostSettings.musicVolume
              )
              tableAudio.setMood(nextState.mood)
              if (!nextState.floor.musicDucked) {
                tableAudio.restoreDucking()
              }
              break
            }
            case 'gm_audio_chunk': {
              tableAudio.enqueuePcmBase64(
                msg.pcmBase64,
                msg.sampleRate || 24000,
                msg.demoTtsText,
                msg.demoVoiceSegments
              )
              break
            }
            case 'gm_barge_in': {
              tableAudio.bargeIn(msg.duckMusicRatio ?? 0.4)
              setLiveSubtitle('')
              break
            }
            case 'gm_subtitle_delta': {
              setLiveSubtitle((prev) => (prev + msg.text).slice(-320))
              break
            }
            case 'transcript_entry': {
              if (msg.entry?.role === 'gm') {
                setLiveSubtitle(msg.entry.text)
              }
              break
            }
            case 'showcase_status': {
              const active = Boolean(msg.active)
              setShowcaseActive(active)
              if (!active) {
                tableAudio.stopShowcaseClip()
                tableAudio.restoreDucking()
                setShowcaseMeta(null)
              }
              break
            }
            case 'showcase_audio_beat': {
              const beat = msg.beat
              if (beat) {
                setShowcaseActive(true)
                setShowcaseMeta({
                  speaker: beat.speaker || 'Мастер',
                  registerLabel: beat.registerLabel || '',
                  beatIndex: Number(msg.beatIndex ?? 0) + 1,
                  totalBeats: Number(msg.totalBeats ?? 8),
                })
                setLiveSubtitle(beat.text || '')
                if (beat.audioUrl) {
                  void tableAudio.playShowcaseClip(
                    beat.audioUrl,
                    beat.role === 'player'
                  )
                }
              }
              break
            }
            case 'onboarding_progress': {
              setPendingOnboardings(Array.isArray(msg.pending) ? msg.pending : [])
              break
            }
            case 'player_joined_spotlight': {
              if (msg.player) {
                tableAudio.playHeroArrivalSfx()
                setArrivalSpotlight({
                  id: `${Date.now()}`,
                  player: msg.player as PlayerCharacter,
                  entranceHook: String(msg.entranceHook || ''),
                  hasSelfie: Boolean(msg.hasSelfie),
                })
                if (arrivalTimerRef.current) window.clearTimeout(arrivalTimerRef.current)
                arrivalTimerRef.current = window.setTimeout(() => {
                  setArrivalSpotlight(null)
                }, 7200)
              }
              break
            }
            case 'player_afk_changed': {
              setAfkToast({
                id: `${Date.now()}`,
                characterName: String(msg.characterName || 'Герой'),
                status: msg.status === 'afk' ? 'afk' : 'active',
                reason: String(msg.reason || ''),
              })
              window.setTimeout(() => setAfkToast(null), 5400)
              break
            }
            case 'floor_updated': {
              setState((prev) => (prev ? { ...prev, floor: msg.floor } : prev))
              if (!msg.floor?.musicDucked) {
                tableAudio.restoreDucking()
              }
              break
            }
            case 'actor_status': {
              setState((prev) => (prev ? { ...prev, actor: msg.actor } : prev))
              break
            }
            case 'dice_rolled': {
              const res = msg.result as DiceRollResult
              setVisibleDiceResult(res)
              tableAudio.playDiceSfx(res.isCritSuccess, res.isCritFail)
              if (diceTimerRef.current) window.clearTimeout(diceTimerRef.current)
              diceTimerRef.current = window.setTimeout(() => {
                setVisibleDiceResult(null)
              }, 6800)
              break
            }
            case 'gold_coin_awarded': {
              tableAudio.playCoinSfx()
              setCoinToast({
                id: `${Date.now()}`,
                characterName: msg.characterName,
                reason: msg.reason,
              })
              window.setTimeout(() => setCoinToast(null), 5200)
              break
            }
            case 'mood_changed': {
              tableAudio.setMood(msg.mood)
              break
            }
          }
        } catch {
          // ignore malformed frame
        }
      }

      ws.onclose = () => {
        setWsConnected(false)
        if (!cancelled) {
          reconnectTimer = window.setTimeout(connect, 1500)
        }
      }
    }

    connect()
    return () => {
      cancelled = true
      if (reconnectTimer) window.clearTimeout(reconnectTimer)
      wsRef.current?.close()
    }
  }, [])

  const qrUrl = useMemo(() => {
    if (!netInfo) return `${window.location.origin}/play`
    if (
      window.location.hostname === 'localhost' ||
      window.location.hostname === '127.0.0.1'
    ) {
      return netInfo.joinUrl
    }
    return `${window.location.origin}/play`
  }, [netInfo])

  const updateHostSettings = async (
    patch: Partial<HostSettings> & { geminiApiKey?: string }
  ) => {
    await handleUnlockAudio()
    await fetch('/api/host/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    })
  }

  const resetCampaign = async () => {
    tableAudio.stopShowcaseClip()
    setShowcaseActive(false)
    setShowcaseMeta(null)
    await fetch('/api/campaign/reset', { method: 'POST' })
    setVisibleDiceResult(null)
    setLiveSubtitle('')
    setShowHostSettings(false)
  }

  const triggerMasterIntro = async () => {
    await handleUnlockAudio()
    wsRef.current?.send(JSON.stringify({ type: 'trigger_intro' }))
  }

  const toggleAutomatedShowcase = async () => {
    await handleUnlockAudio()
    if (showcaseActive) {
      tableAudio.stopShowcaseClip()
      wsRef.current?.send(JSON.stringify({ type: 'stop_showcase' }))
    } else {
      wsRef.current?.send(JSON.stringify({ type: 'run_showcase' }))
    }
  }

  const dismissHandout = () => {
    wsRef.current?.send(JSON.stringify({ type: 'dismiss_handout' }))
  }

  const latestSubtitle = useMemo(() => {
    if (liveSubtitle.trim()) return liveSubtitle.trim()
    const gmLines = state?.recentTranscript.filter((t) => t.role === 'gm') || []
    return gmLines.length > 0 ? gmLines[gmLines.length - 1].text : ''
  }, [liveSubtitle, state?.recentTranscript])

  if (!state) {
    return (
      <main className="flex h-screen w-screen items-center justify-center bg-stone-950 text-amber-100">
        <div className="text-center">
          <p className="font-display text-3xl font-bold">Зажигаем фонари в таверне...</p>
          <p className="mt-2 text-sm text-stone-400">Подключение к серверу Infinite Dungeon TV</p>
        </div>
      </main>
    )
  }

  const activeHandout = state.currentScene.activeHandout

  return (
    <main
      onClick={() => {
        if (!audioUnlocked) void handleUnlockAudio()
      }}
      className="relative h-screen w-screen overflow-hidden bg-stone-950 select-none"
    >
      {/* 100% Fullscreen Scene Stage with Smooth Cinematic Camera Cut Crossfade */}
      <div className="absolute inset-0 overflow-hidden bg-stone-950">
        <AnimatePresence mode="sync">
          <motion.img
            key={state.currentScene.backgroundImageUrl}
            src={state.currentScene.backgroundImageUrl}
            alt={state.currentScene.name}
            initial={{ opacity: 0, scale: 1.035 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.45, ease: 'easeOut' }}
            className="ken-burns-stage absolute inset-0 h-full w-full object-cover"
          />
        </AnimatePresence>
        {/* Cinematic Top & Bottom Vignettes for HUD legibility */}
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-b from-stone-950/80 via-transparent to-stone-950/92" />
      </div>

      {/* Top HUD Bar */}
      <header className="relative z-20 flex items-start justify-between gap-6 px-7 pt-5">
        {/* Top-Left: Campaign & Scene Title */}
        <div className="max-w-2xl">
          <div className="flex flex-wrap items-center gap-2.5 text-xs font-bold tracking-wider text-amber-300/90 uppercase">
            <span>Эпизод {state.episodeNumber}</span>
            <span className="text-stone-500">•</span>
            <span>{MOOD_LABELS_RU[state.mood] || state.mood}</span>
            <span className="text-stone-500">•</span>
            <span className={wsConnected ? 'text-emerald-400' : 'text-red-400'}>
              {wsConnected ? 'Стол онлайн' : 'Переподключение...'}
            </span>
          </div>
          <h1 className="font-display mt-1 text-3xl font-bold text-amber-50 drop-shadow-md md:text-4xl">
            {state.title}: {state.currentScene.name}
          </h1>
          <p className="mt-1 line-clamp-2 max-w-lg text-sm text-stone-200/85 drop-shadow">
            {state.currentScene.description}
          </p>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            {!audioUnlocked ? (
              <button
                id="btn-unlock-audio"
                onClick={(e) => {
                  e.stopPropagation()
                  void handleUnlockAudio()
                }}
                className="flex items-center gap-2 rounded-xl bg-amber-500 px-4 py-2 text-xs font-extrabold text-stone-950 shadow-lg transition hover:bg-amber-400"
              >
                <VolumeX className="h-4 w-4" /> Включить колонки стола (Голос + Музыка)
              </button>
            ) : (
              <span className="inline-flex items-center gap-1.5 rounded-xl bg-stone-900/80 px-3 py-1.5 text-xs font-semibold text-emerald-300 ring-1 ring-amber-200/15">
                <Volume2 className="h-3.5 w-3.5" /> Звук активен
              </span>
            )}

            <button
              id="btn-trigger-intro"
              onClick={(e) => {
                e.stopPropagation()
                void triggerMasterIntro()
              }}
              className="flex items-center gap-1.5 rounded-xl bg-stone-900/85 px-3.5 py-2 text-xs font-bold text-amber-200 ring-1 ring-amber-200/20 transition hover:bg-stone-800"
            >
              <Sparkles className="h-3.5 w-3.5 text-amber-400" /> Слово Мастеру
            </button>

            <button
              id="btn-run-showcase"
              onClick={(e) => {
                e.stopPropagation()
                void toggleAutomatedShowcase()
              }}
              className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-extrabold shadow-lg transition ${
                showcaseActive
                  ? 'bg-red-600 text-amber-50 ring-1 ring-red-300/40 hover:bg-red-500'
                  : 'bg-emerald-500 text-stone-950 ring-1 ring-emerald-200/40 hover:bg-emerald-400'
              }`}
            >
              {showcaseActive ? (
                <>
                  <Square className="h-3.5 w-3.5 fill-current" /> Стоп прогон (
                  {showcaseMeta ? `${showcaseMeta.beatIndex}/${showcaseMeta.totalBeats}` : '...'})
                </>
              ) : (
                <>
                  <Play className="h-3.5 w-3.5 fill-current" /> Авто-прогон (Мастер + 3 Игрока)
                </>
              )}
            </button>

            {/* Director Camera Lens Switcher (Guy Ritchie / Tarantino / Wes Anderson) */}
            {state.currentScene.cameraShots && state.currentScene.cameraShots.length > 1 && (
              <div
                id="director-camera-switcher"
                className="inline-flex items-center gap-1 rounded-xl bg-stone-950/85 p-1 ring-1 ring-amber-200/20"
              >
                {(
                  [
                    ['guy_ritchie', 'Камера: Гай Ричи'],
                    ['tarantino', 'Тарантино'],
                    ['tarantino_impact', 'Kill Bill (Удар)'],
                    ['wes_anderson', 'Уэс Андерсон'],
                  ] as const
                ).map(([lensKey, shortLabel]) => {
                  const isActive = (state.currentScene.activeLens || 'guy_ritchie') === lensKey
                  return (
                    <button
                      key={lensKey}
                      id={`btn-lens-${lensKey}`}
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation()
                        wsRef.current?.send(
                          JSON.stringify({ type: 'set_director_lens', lens: lensKey })
                        )
                      }}
                      className={`rounded-lg px-2.5 py-1 text-[11px] font-extrabold transition ${
                        isActive
                          ? 'bg-amber-500 text-stone-950 shadow'
                          : 'text-stone-300 hover:bg-stone-800 hover:text-amber-200'
                      }`}
                    >
                      {shortLabel}
                    </button>
                  )
                })}
              </div>
            )}

            {/* Law #0 Pop-Culture Easter-Egg Radar Pill */}
            {(() => {
              const activeShot = state.currentScene.cameraShots?.find(
                (s) => s.lens === (state.currentScene.activeLens || 'guy_ritchie')
              )
              const shotEggs = activeShot?.easterEggs || []
              if (!shotEggs.length) return null
              const discovered = state.currentScene.discoveredEasterEggs || []
              const foundInShot = shotEggs.filter((e) => discovered.includes(e)).length
              return (
                <div className="relative">
                  <button
                    id="btn-easter-egg-radar"
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation()
                      setShowEggRadar((v) => !v)
                    }}
                    className="flex items-center gap-1.5 rounded-xl bg-stone-950/85 px-3 py-1.5 text-[11px] font-extrabold text-amber-200 ring-1 ring-amber-300/30 transition hover:bg-stone-900"
                  >
                    <Compass className="h-3.5 w-3.5 text-amber-400" />
                    <span>
                      Пасхалки в кадре: {foundInShot}/{shotEggs.length}
                    </span>
                  </button>

                  {showEggRadar && (
                    <div
                      id="easter-egg-radar-panel"
                      onClick={(e) => e.stopPropagation()}
                      className="tavern-panel absolute top-11 left-0 z-40 w-96 rounded-2xl p-4 shadow-2xl"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[10px] font-extrabold tracking-wider text-amber-400 uppercase">
                          Закон #0: Поп-культурный код ПЧК
                        </span>
                        <button
                          type="button"
                          onClick={() => setShowEggRadar(false)}
                          className="rounded-md p-0.5 text-stone-400 hover:text-amber-200"
                        >
                          <X className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      {revealEggSpoilers && activeShot?.homageTitle && (
                        <p className="mt-1 text-xs font-bold text-amber-100">
                          {activeShot.homageTitle}
                        </p>
                      )}
                      <ul className="mt-2.5 space-y-1.5 text-xs">
                        {shotEggs.map((egg, idx) => {
                          const isFound = discovered.includes(egg)
                          return (
                            <li
                              key={egg}
                              className={`rounded-lg px-2.5 py-1.5 ${
                                isFound
                                  ? 'bg-emerald-950/80 font-bold text-emerald-200 ring-1 ring-emerald-400/30'
                                  : 'bg-stone-900/85 text-stone-300'
                              }`}
                            >
                              {isFound
                                ? `✓ ${egg}`
                                : revealEggSpoilers
                                  ? `• ${egg}`
                                  : `🔒 Фишечка #${idx + 1} — найди на экране с телефона (+1 монета)`}
                            </li>
                          )
                        })}
                      </ul>
                      <button
                        id="btn-reveal-egg-spoilers"
                        type="button"
                        onClick={() => setRevealEggSpoilers((v) => !v)}
                        className="mt-3 w-full rounded-lg bg-stone-800 py-1.5 text-[11px] font-bold text-amber-200 hover:bg-stone-700"
                      >
                        {revealEggSpoilers
                          ? 'Скрыть подсказки от игроков'
                          : 'Шпаргалка хоста: показать все отсылки'}
                      </button>
                    </div>
                  )}
                </div>
              )
            })()}
          </div>
        </div>

        {/* Top-Right: Master Status, Map Toggle, Host Gear & Collapsible QR Code */}
        <aside className="flex items-start gap-3">
          {/* Master Live Status */}
          <div
            id="master-status-badge"
            className="tavern-panel flex items-center gap-3 rounded-2xl px-4 py-2.5"
          >
            <div className="flex h-5 items-end gap-0.5">
              {[0, 1, 2, 3].map((bar) => (
                <span
                  key={bar}
                  style={{ animationDelay: `${bar * 120}ms` }}
                  className={`w-1 rounded-full transition-all ${
                    state.actor.status === 'speaking'
                      ? 'sound-bar h-5 bg-amber-400'
                      : state.floor.activeSpeakerId
                        ? 'sound-bar h-4 bg-emerald-400'
                        : 'h-1.5 bg-stone-500'
                  }`}
                />
              ))}
            </div>
            <div>
              <p className="text-xs font-extrabold text-amber-50">
                {state.hostSettings.masterPaused
                  ? 'Мастер на паузе'
                  : state.floor.activeCharacterName
                    ? `Слушает: ${state.floor.activeCharacterName}`
                    : state.actor.status === 'speaking'
                      ? 'Мастер вещает'
                      : state.actor.mode === 'demo_fallback'
                        ? 'Мастер готов (Демо ПЧК)'
                        : 'Мастер слушает стол'}
              </p>
              <p className="text-[11px] text-stone-400">
                {state.actor.mode === 'gemini_live'
                  ? state.actor.model
                  : 'Демо-голос без траты токенов'}
              </p>
            </div>
          </div>

          {/* Tactical Map Button */}
          <button
            id="btn-toggle-map"
            onClick={(e) => {
              e.stopPropagation()
              setShowMap((v) => !v)
            }}
            title="Тактическая карта"
            className="tavern-panel flex items-center gap-2 rounded-2xl px-3.5 py-3 text-xs font-bold text-amber-100 transition hover:bg-stone-800"
          >
            <MapIcon className="h-4 w-4 text-amber-400" />
            <span className="hidden lg:inline">Карта</span>
          </button>

          {/* Host Settings Gear */}
          <button
            id="btn-host-settings"
            onClick={(e) => {
              e.stopPropagation()
              setShowHostSettings(true)
            }}
            title="Настройки хоста"
            className="tavern-panel rounded-2xl p-3 text-stone-200 transition hover:bg-stone-800 hover:text-amber-200"
          >
            <Settings className="h-4 w-4" />
          </button>

          {/* Collapsible QR Code Card */}
          <div className="tavern-panel rounded-2xl p-3">
            <div className="flex items-center justify-between gap-3">
              <button
                id="btn-toggle-qr"
                onClick={(e) => {
                  e.stopPropagation()
                  setQrCollapsed((c) => !c)
                }}
                className="flex items-center gap-1.5 text-xs font-extrabold text-amber-200"
              >
                <QrCode className="h-4 w-4 text-amber-400" />
                <span>{qrCollapsed ? 'Вход игроков' : 'Присоединиться'}</span>
              </button>
              <a
                id="link-open-play-tab"
                href={`/play?slot=${state.players.length + 1}`}
                target="_blank"
                rel="noreferrer"
                onClick={(e) => e.stopPropagation()}
                title="Открыть мобильный пульт нового гостя в соседней вкладке"
                className="text-stone-400 hover:text-amber-300"
              >
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </div>

            {!qrCollapsed && (
              <div className="mt-2.5 flex flex-col items-center">
                <div className="rounded-xl bg-amber-50 p-2 shadow-inner">
                  <QRCodeSVG value={qrUrl} size={108} level="M" />
                </div>
                <p
                  id="table-join-url"
                  className="font-mono-num mt-2 max-w-[148px] truncate text-center text-[10px] text-stone-300"
                  title={qrUrl}
                >
                  {qrUrl.replace(/^https?:\/\//, '')}
                </p>
              </div>
            )}

            {pendingOnboardings.length > 0 && (
              <div
                id="table-onboarding-progress"
                className="mt-2.5 max-w-[154px] rounded-xl bg-amber-500/15 px-2.5 py-1.5 text-[10px] font-bold text-amber-200 ring-1 ring-amber-400/35"
              >
                <span className="animate-pulse">🎨 За кулисами:</span>{' '}
                {pendingOnboardings.map((j) => j.realName).join(', ')} куёт героя...
              </div>
            )}
          </div>
        </aside>
      </header>

      {/* Center Dynamic Overlays: Dice Check / d20 Roll Animation */}
      <D20Overlay
        activeRequest={state.activeDiceRequest}
        visibleResult={visibleDiceResult}
        onDismissResult={() => setVisibleDiceResult(null)}
      />

      {/* Dynamic Drop-In New Hero Arrival Spotlight */}
      <AnimatePresence>
        {arrivalSpotlight && (
          <motion.div
            key={arrivalSpotlight.id}
            id="table-arrival-spotlight"
            initial={{ opacity: 0, y: -42, scale: 0.88 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -24, scale: 0.94 }}
            transition={{ type: 'spring', stiffness: 320, damping: 24 }}
            onClick={(e) => {
              e.stopPropagation()
              setArrivalSpotlight(null)
            }}
            className="tavern-panel fixed top-24 left-1/2 z-40 flex w-full max-w-2xl -translate-x-1/2 cursor-pointer items-center gap-5 rounded-3xl border-2 border-amber-400/70 p-5 shadow-2xl"
          >
            <div className="relative shrink-0">
              <img
                src={arrivalSpotlight.player.portraitUrl}
                alt={arrivalSpotlight.player.characterName}
                className="h-28 w-28 rounded-2xl border-2 border-amber-300 object-cover shadow-xl"
              />
              {arrivalSpotlight.player.tokenUrl && (
                <img
                  src={arrivalSpotlight.player.tokenUrl}
                  alt="Фишка карты"
                  title="Прозрачная фишка для тактической карты"
                  className="absolute -right-3 -bottom-3 h-12 w-12 object-contain drop-shadow-lg"
                />
              )}
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 text-[11px] font-extrabold tracking-wider text-amber-400 uppercase">
                <Sparkles className="h-3.5 w-3.5" />
                <span>
                  {arrivalSpotlight.hasSelfie
                    ? 'Новый герой по селфи врывается за стол!'
                    : 'Новый герой врывается за стол!'}
                </span>
              </div>
              <h2 className="font-display mt-0.5 truncate text-2xl font-bold text-amber-50">
                {arrivalSpotlight.player.characterName}{' '}
                <span className="text-sm font-semibold text-stone-400">
                  ({arrivalSpotlight.player.realName})
                </span>
              </h2>
              <p className="text-xs font-bold text-amber-200/90">
                {arrivalSpotlight.player.raceClass}
              </p>
              {arrivalSpotlight.entranceHook && (
                <p className="mt-1.5 line-clamp-2 text-xs leading-relaxed text-stone-200">
                  {arrivalSpotlight.entranceHook}
                </p>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* AFK / Return Toast */}
      <AnimatePresence>
        {afkToast && (
          <motion.div
            key={afkToast.id}
            id="table-afk-toast"
            initial={{ opacity: 0, y: -24 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -16 }}
            className="tavern-panel fixed top-24 right-8 z-35 max-w-sm rounded-2xl px-4 py-3 text-xs text-amber-100 shadow-xl"
          >
            {afkToast.status === 'afk' ? (
              <p>
                🍺 <strong>{afkToast.characterName}</strong> временно выпал из сцены:{' '}
                <span className="text-stone-300">{afkToast.reason}</span>
              </p>
            ) : (
              <p>
                ⚔️ <strong>{afkToast.characterName}</strong> вернулся за игровой стол!
              </p>
            )}
          </motion.div>
        )}
      </AnimatePresence>

      {/* Center Handout Prop Card ("Вынесите карточку!") */}
      <AnimatePresence>
        {activeHandout && (
          <motion.div
            key={activeHandout.id}
            id="table-handout-overlay"
            initial={{ opacity: 0, scale: 0.85, rotate: -1.5 }}
            animate={{ opacity: 1, scale: 1, rotate: 0 }}
            exit={{ opacity: 0, scale: 0.9 }}
            className="fixed inset-0 z-35 flex items-center justify-center bg-black/65 px-6 backdrop-blur-xs"
          >
            <div className="parchment-card relative w-full max-w-xl rounded-2xl p-6">
              <button
                id="btn-dismiss-handout"
                onClick={dismissHandout}
                className="absolute top-4 right-4 rounded-lg bg-stone-900/15 p-1.5 text-stone-800 hover:bg-stone-900/25"
              >
                <X className="h-5 w-5" />
              </button>
              <div className="flex items-center gap-2 text-xs font-extrabold tracking-widest text-amber-900 uppercase">
                <ScrollText className="h-4 w-4" /> Вынесите карточку на стол!
              </div>
              <h2 className="font-display mt-1.5 text-2xl font-bold text-stone-900">
                {activeHandout.title}
              </h2>
              {activeHandout.imageUrl && (
                <div className="mt-3 overflow-hidden rounded-xl border border-stone-800/40 shadow-md">
                  <img
                    src={activeHandout.imageUrl}
                    alt={activeHandout.title}
                    className="max-h-64 w-full object-cover"
                  />
                </div>
              )}
              <p className="mt-3.5 text-sm leading-relaxed whitespace-pre-line font-medium text-stone-800">
                {activeHandout.bodyText}
              </p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Gold Coin Award Toast ("Вынесите золотую монету!") */}
      <AnimatePresence>
        {coinToast && (
          <motion.div
            key={coinToast.id}
            id="table-coin-toast"
            initial={{ opacity: 0, y: -36, scale: 0.9 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -24 }}
            className="tavern-panel fixed top-24 left-1/2 z-40 flex -translate-x-1/2 items-center gap-4 rounded-2xl px-6 py-4"
          >
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-amber-400 text-stone-950 shadow-lg">
              <Coins className="h-7 w-7" />
            </div>
            <div>
              <p className="font-display text-xl font-bold text-amber-300">
                Вынесите золотую монету для {coinToast.characterName}!
              </p>
              <p className="text-xs text-stone-200">{coinToast.reason}</p>
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* Bottom Stage: Subtitle Strip + Party Strip */}
      <footer className="fixed inset-x-0 bottom-0 z-20 flex flex-col gap-3 px-7 pb-5">
        {latestSubtitle && (
          <motion.div
            key={latestSubtitle.slice(0, 32)}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            id="table-gm-subtitle"
            className="mx-auto max-w-4xl rounded-2xl bg-stone-950/88 px-6 py-3 text-center text-base font-medium text-amber-50/95 shadow-2xl ring-1 ring-amber-200/20 backdrop-blur-md"
          >
            {showcaseMeta && (
              <div className="mb-1.5 flex flex-wrap items-center justify-center gap-2 text-xs">
                <span className="rounded-full bg-amber-500/20 px-2.5 py-0.5 font-extrabold text-amber-300 ring-1 ring-amber-400/30">
                  Сцена {showcaseMeta.beatIndex}/{showcaseMeta.totalBeats} • {showcaseMeta.speaker}
                </span>
                {showcaseMeta.registerLabel && (
                  <span className="text-stone-300">{showcaseMeta.registerLabel}</span>
                )}
              </div>
            )}
            <p>{latestSubtitle}</p>
          </motion.div>
        )}

        {/* Party Strip */}
        <section
          id="table-party-strip"
          aria-label="Герои за столом"
          className="flex items-end justify-center gap-4 overflow-x-auto py-1"
        >
          {state.players.length === 0 ? (
            <div className="tavern-panel flex items-center gap-3 rounded-2xl px-6 py-4 text-sm text-stone-200">
              <Compass className="h-5 w-5 text-amber-400" />
              <span>
                Стол ждет героев! Отсканируйте QR-код справа сверху с телефона (или откройте{' '}
                <a
                  href="/play?slot=1"
                  target="_blank"
                  rel="noreferrer"
                  className="font-bold text-amber-300 underline"
                >
                  пульт игрока
                </a>
                ), чтобы сделать селфи и ворваться в партию.
              </span>
            </div>
          ) : (
            state.players.map((hero) => {
              const isSpeaking = state.floor.activeSpeakerId === hero.id
              const isAfk = hero.status === 'afk'

              return (
                <motion.article
                  key={hero.id}
                  id={`party-card-${hero.id}`}
                  layout
                  initial={{ opacity: 0, y: 42, scale: 0.88 }}
                  animate={{
                    opacity: isAfk ? 0.58 : 1,
                    scale: isSpeaking ? 1.07 : 1,
                    y: isSpeaking ? -10 : 0,
                  }}
                  transition={{ type: 'spring', stiffness: 360, damping: 26 }}
                  onClick={(e) => {
                    e.stopPropagation()
                    setInspectedHeroId(hero.id)
                  }}
                  title="Нажмите, чтобы открыть полный лист героя ПЧК"
                  className={`relative flex w-52 shrink-0 cursor-pointer flex-col overflow-hidden rounded-2xl border bg-stone-950 shadow-2xl transition hover:border-amber-300/60 ${
                    isSpeaking
                      ? 'border-amber-400 ring-2 ring-amber-400'
                      : 'border-amber-100/20'
                  } ${isAfk ? 'grayscale' : ''}`}
                >
                  {/* Full Uncropped 1:1 ПЧК Character Portrait on Warm Burlap */}
                  <div className="relative aspect-square w-full overflow-hidden bg-[#4a321f]">
                    <img
                      src={hero.portraitUrl}
                      alt={hero.characterName}
                      className="h-full w-full object-cover"
                    />
                    {isAfk && (
                      <div className="absolute inset-x-0 bottom-2 mx-auto w-fit rounded-full bg-stone-950/90 px-3 py-0.5 text-[10px] font-extrabold tracking-wider text-amber-300 uppercase ring-1 ring-amber-400/50">
                        AFK • отошёл
                      </div>
                    )}

                    {/* Top-Left Iconic ПЧК Riveted Iron AC Shield + Crimson HP Heart */}
                    <div className="absolute top-2 left-2 flex flex-col items-center gap-1">
                      <div
                        title={`Класс брони: ${hero.ac}`}
                        className="relative flex h-8 w-7 items-center justify-center"
                      >
                        <Shield className="h-8 w-7 fill-stone-700 text-stone-300 drop-shadow-md" />
                        <span className="font-mono-num relative z-10 text-[11px] font-extrabold text-white">
                          {hero.ac}
                        </span>
                      </div>
                      <div
                        title={`Здоровье: ${hero.hp}/${hero.maxHp}`}
                        className="relative flex h-7 w-7 items-center justify-center rounded-full bg-red-600/95 shadow-md ring-1 ring-red-300/50"
                      >
                        <span className="font-mono-num text-[11px] font-extrabold text-white">
                          {hero.hp}
                        </span>
                      </div>
                    </div>

                    {/* Top-Right Gold Coins + Active Mic Badge */}
                    <div className="absolute top-2 right-2 flex flex-col items-end gap-1.5">
                      <span className="font-mono-num inline-flex items-center gap-1 rounded-lg bg-stone-950/80 px-2 py-0.5 text-xs font-extrabold text-amber-300 shadow ring-1 ring-amber-300/30">
                        <Coins className="h-3 w-3" /> {hero.goldCoins}
                      </span>
                      {isSpeaking && (
                        <span className="flex h-6 w-6 items-center justify-center rounded-full bg-amber-400 text-stone-950 shadow-lg">
                          <Mic className="h-3.5 w-3.5" />
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Bottom Broadcast Nameplate (never obscures chest details!) */}
                  <div className="border-t border-amber-200/10 bg-stone-950 px-2.5 py-2 text-center">
                    <p className="truncate text-[10px] font-semibold tracking-wide text-amber-200/85">
                      {isAfk ? 'отошел (AFK)' : hero.raceClass.toLowerCase()}
                    </p>
                    <h3 className="font-display truncate text-base leading-tight font-bold tracking-wide text-white uppercase">
                      {hero.characterName}
                    </h3>
                    <p className="truncate text-[10px] text-stone-400">
                      {isSpeaking ? '🎙️ В эфире' : `Игрок: ${hero.realName}`}
                    </p>
                  </div>
                </motion.article>
              )
            })
          )}
        </section>
      </footer>

      {/* Tactical Map Modal */}
      <AnimatePresence>
        {showMap && (
          <TacticalMapModal
            sceneName={state.currentScene.name}
            mapGrid={state.currentScene.mapGrid}
            players={state.players}
            onClose={() => setShowMap(false)}
          />
        )}
      </AnimatePresence>

      {/* Iconic 2-Column ПЧК Character Intro Sheet Modal */}
      <AnimatePresence>
        {inspectedHeroId &&
          state.players.some((p) => p.id === inspectedHeroId) && (
            <CharacterSheetModal
              hero={state.players.find((p) => p.id === inspectedHeroId)!}
              onClose={() => setInspectedHeroId(null)}
            />
          )}
      </AnimatePresence>

      {/* Host Settings Drawer */}
      {showHostSettings && (
        <HostSettingsDrawer
          settings={state.hostSettings}
          actor={state.actor}
          caCertDownloadUrl={netInfo?.caCertDownloadUrl}
          onUpdate={updateHostSettings}
          onResetCampaign={resetCampaign}
          onClose={() => setShowHostSettings(false)}
        />
      )}
    </main>
  )
}
