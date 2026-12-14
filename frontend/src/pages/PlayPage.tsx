import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Camera,
  Coins,
  Coffee,
  Dices,
  ImagePlus,
  Lock,
  MessageSquareLock,
  Mic,
  RefreshCw,
  ScrollText,
  Send,
  Shield,
  Sparkles,
  Trash2,
  UserCheck,
} from 'lucide-react'
import { MicPttStreamer } from '../lib/micPttStreamer'
import {
  STAT_META,
  type AdvantageMode,
  type ArchetypePreset,
  type DiceRollResult,
  type GameState,
  type NetworkInfo,
  type PlayerCharacter,
  type StatKey,
} from '../types/game'

type MobileTab = 'actions' | 'hero' | 'whisper'

const VIBE_CHIPS: ReadonlyArray<{ tag: string; emoji: string; hint: string }> = [
  { tag: 'Следопыт с паразитом', emoji: '🪱', hint: 'С телепатическим червём' },
  { tag: 'Алкаш-маг', emoji: '🍷', hint: 'Чародей на самогоне' },
  { tag: 'Душный паладин', emoji: '📜', hint: 'СНиПы и печати Света' },
  { tag: 'Хитрый гоблин', emoji: '🗡️', hint: 'Решала и карманник' },
  { tag: 'Бард-решала', emoji: '🪕', hint: 'Шансон и взятки' },
  { tag: 'Случайный трэш', emoji: '🎲', hint: 'На волю Режиссёра!' },
]

const FORGING_JOKES: ReadonlyArray<string> = [
  'Мастер придумывает, как тебя унизить...',
  'Рисуем твой шарж на мешковине ПЧК (Nano Banana 3)...',
  'Вырезаем прозрачную фишку для тактической карты...',
  'Прячем тебя в бочку с квашеной капустой для врыва...',
]

function compressImageToDataUrl(source: HTMLImageElement | HTMLVideoElement, mirror = false): string {
  const srcW = source instanceof HTMLVideoElement ? source.videoWidth || 640 : source.naturalWidth || 640
  const srcH = source instanceof HTMLVideoElement ? source.videoHeight || 640 : source.naturalHeight || 640
  const side = Math.min(srcW, srcH)
  const sx = Math.max(0, Math.floor((srcW - side) / 2))
  const sy = Math.max(0, Math.floor((srcH - side) * 0.32))
  const target = Math.min(720, Math.max(320, side))

  const canvas = document.createElement('canvas')
  canvas.width = target
  canvas.height = target
  const ctx = canvas.getContext('2d')
  if (!ctx) return ''
  if (mirror) {
    ctx.translate(target, 0)
    ctx.scale(-1, 1)
  }
  ctx.drawImage(source, sx, sy, side, side, 0, 0, target, target)
  return canvas.toDataURL('image/jpeg', 0.86)
}

export function PlayPage() {
  const slotParam = useMemo(
    () => new URLSearchParams(window.location.search).get('slot') || '',
    []
  )
  const storageKey = slotParam ? `idtv_player_id_${slotParam}` : 'idtv_player_id'

  const [playerId, setPlayerId] = useState<string | null>(() =>
    window.localStorage.getItem(storageKey)
  )
  const [state, setState] = useState<GameState | null>(null)
  const [_archetypes, setArchetypes] = useState<ArchetypePreset[]>([])
  const [wsConnected, setWsConnected] = useState(false)

  // Onboarding form state
  const [realName, setRealName] = useState('')
  const [characterName, setCharacterName] = useState('')
  const [selectedTags, setSelectedTags] = useState<string[]>(['Случайный трэш'])
  const [selfieDataUrl, setSelfieDataUrl] = useState<string | null>(null)
  const [cameraOpen, setCameraOpen] = useState(false)
  const [cameraError, setCameraError] = useState<string | null>(null)
  const [joining, setJoining] = useState(false)
  const [joinJokeIdx, setJoinJokeIdx] = useState(0)
  const [joinElapsedSec, setJoinElapsedSec] = useState(0)
  const [forceRegenerate, setForceRegenerate] = useState(false)

  // Mobile controller runtime state
  const [activeTab, setActiveTab] = useState<MobileTab>('actions')
  const [isHoldingPtt, setIsHoldingPtt] = useState(false)
  const [floorDeniedBanner, setFloorDeniedBanner] = useState<string | null>(null)
  const [micWarning, setMicWarning] = useState<string | null>(null)
  const [quickSpeech, setQuickSpeech] = useState('')
  const [selectedStat, setSelectedStat] = useState<StatKey>('cha')
  const [advantageMode, setAdvantageMode] = useState<AdvantageMode>('normal')
  const [whisperText, setWhisperText] = useState('')
  const [whisperSentNote, setWhisperSentNote] = useState<string | null>(null)
  const [eggGuess, setEggGuess] = useState('')
  const [eggFeedbackNote, setEggFeedbackNote] = useState<{ ok: boolean; text: string } | null>(null)
  const [myLastRoll, setMyLastRoll] = useState<DiceRollResult | null>(null)

  const wsRef = useRef<WebSocket | null>(null)
  const micRef = useRef<MicPttStreamer | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const cameraStreamRef = useRef<MediaStream | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    document.title = 'Пульт героя — Infinite Dungeon TV'
    fetch('/api/network-info')
      .then((r) => r.json())
      .then((info: NetworkInfo) => {
        setArchetypes(info.archetypes || [])
      })
      .catch(() => {})

    fetch('/api/state')
      .then((r) => r.json())
      .then((s: GameState) => setState(s))
      .catch(() => {})

    return () => {
      micRef.current?.dispose()
    }
  }, [])

  const me: PlayerCharacter | undefined = useMemo(
    () => state?.players.find((p) => p.id === playerId),
    [state?.players, playerId]
  )

  // Connect player WebSocket once player exists in GameState
  useEffect(() => {
    if (!playerId) return
    let cancelled = false
    let reconnectTimer: number | null = null

    const connect = () => {
      if (cancelled) return
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/play/${playerId}`)
      ws.binaryType = 'arraybuffer'
      wsRef.current = ws

      ws.onopen = () => setWsConnected(true)

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data)
          switch (msg.type) {
            case 'state_sync': {
              const nextState = msg.state as GameState
              setState(nextState)
              if (nextState.lastDiceResult?.playerId === playerId) {
                setMyLastRoll(nextState.lastDiceResult)
              }
              break
            }
            case 'floor_updated': {
              setState((prev) => (prev ? { ...prev, floor: msg.floor } : prev))
              if (msg.floor?.activeSpeakerId !== playerId) {
                setIsHoldingPtt(false)
                micRef.current?.stop()
              }
              break
            }
            case 'floor_denied': {
              setIsHoldingPtt(false)
              micRef.current?.stop()
              if ('vibrate' in navigator) {
                navigator.vibrate(msg.vibrateMs || 120)
              }
              setFloorDeniedBanner(`Эфир занят: говорит ${msg.activeCharacterName}`)
              window.setTimeout(() => setFloorDeniedBanner(null), 2400)
              break
            }
            case 'floor_preempted': {
              setIsHoldingPtt(false)
              micRef.current?.stop()
              setFloorDeniedBanner(`${msg.byCharacterName} перехватил эфир`)
              window.setTimeout(() => setFloorDeniedBanner(null), 2200)
              break
            }
            case 'dice_rolled': {
              if (msg.result?.playerId === playerId) {
                setMyLastRoll(msg.result as DiceRollResult)
              }
              break
            }
            case 'whisper_ack': {
              setWhisperSentNote('Тайный шепот доставлен Мастеру!')
              window.setTimeout(() => setWhisperSentNote(null), 3000)
              break
            }
            case 'easter_egg_feedback': {
              setEggFeedbackNote({
                ok: Boolean(msg.matched),
                text: String(msg.message || ''),
              })
              window.setTimeout(() => setEggFeedbackNote(null), 5000)
              break
            }
          }
        } catch {
          // ignore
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
  }, [playerId])

  const stopCameraStream = useCallback(() => {
    if (cameraStreamRef.current) {
      cameraStreamRef.current.getTracks().forEach((t) => t.stop())
      cameraStreamRef.current = null
    }
    setCameraOpen(false)
  }, [])

  useEffect(() => {
    return () => {
      stopCameraStream()
    }
  }, [stopCameraStream])

  useEffect(() => {
    if (!joining) {
      setJoinJokeIdx(0)
      setJoinElapsedSec(0)
      return
    }
    const jokeTimer = window.setInterval(() => {
      setJoinJokeIdx((i) => (i + 1) % FORGING_JOKES.length)
    }, 2700)
    const secTimer = window.setInterval(() => {
      setJoinElapsedSec((s) => s + 1)
    }, 1000)
    return () => {
      window.clearInterval(jokeTimer)
      window.clearInterval(secTimer)
    }
  }, [joining])

  const openFrontCamera = async () => {
    setCameraError(null)
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraError('Живая камера требует HTTPS — нажми «Фото / Галерея» рядом (работает везде!).')
      fileInputRef.current?.click()
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 720 }, height: { ideal: 720 } },
        audio: false,
      })
      cameraStreamRef.current = stream
      setCameraOpen(true)
      window.setTimeout(() => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream
          void videoRef.current.play().catch(() => {})
        }
      }, 40)
    } catch {
      setCameraError('Доступ к камере отклонён или нужен HTTPS — выбери селфи кнопкой «Фото / Галерея».')
    }
  }

  const captureFromVideo = () => {
    if (!videoRef.current) return
    const dataUrl = compressImageToDataUrl(videoRef.current, true)
    if (dataUrl) {
      setSelfieDataUrl(dataUrl)
    }
    stopCameraStream()
  }

  const handleGalleryFile = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      const img = new Image()
      img.onload = () => {
        const compressed = compressImageToDataUrl(img, false)
        if (compressed) {
          setSelfieDataUrl(compressed)
          setCameraError(null)
        }
      }
      img.src = String(reader.result || '')
    }
    reader.readAsDataURL(file)
    e.target.value = ''
  }

  const toggleVibeTag = (tag: string) => {
    setSelectedTags((prev) => {
      if (prev.includes(tag)) {
        return prev.length > 1 ? prev.filter((t) => t !== tag) : prev
      }
      if (prev.length >= 2) {
        return [prev[1], tag]
      }
      return [...prev, tag]
    })
  }

  const handleJoin = async (e: React.FormEvent) => {
    e.preventDefault()
    if (joining) return
    stopCameraStream()
    setJoining(true)
    try {
      const resp = await fetch('/api/players/join', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          playerId: forceRegenerate ? null : playerId,
          realName: realName.trim() || 'Гость',
          characterName: characterName.trim(),
          vibeTags: selectedTags,
          selfieDataUrl,
          regenerate: forceRegenerate,
        }),
      })
      const data = await resp.json()
      const created = data.player as PlayerCharacter
      window.localStorage.setItem(storageKey, created.id)
      setPlayerId(created.id)
      setForceRegenerate(false)
      setState(data.state as GameState)
    } finally {
      setJoining(false)
    }
  }

  const startPtt = useCallback(async () => {
    if (!me || !wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return

    // Floor Lock check on client before opening mic
    const lockedByOther =
      state?.hostSettings.floorMode === 'hard_lock' &&
      state.floor.activeSpeakerId &&
      state.floor.activeSpeakerId !== me.id

    if (lockedByOther) {
      wsRef.current.send(JSON.stringify({ type: 'ptt_start' }))
      return
    }

    setIsHoldingPtt(true)
    wsRef.current.send(JSON.stringify({ type: 'ptt_start' }))

    if (!micRef.current) {
      micRef.current = new MicPttStreamer()
    }
    const res = await micRef.current.start((pcmBuffer) => {
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(pcmBuffer)
      }
    })
    if (!res.ok && res.error) {
      setMicWarning(res.error)
    } else {
      setMicWarning(null)
    }
  }, [me, state?.floor.activeSpeakerId, state?.hostSettings.floorMode])

  const stopPtt = useCallback(() => {
    micRef.current?.stop()
    if (isHoldingPtt) {
      setIsHoldingPtt(false)
      if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'ptt_end' }))
      }
    }
  }, [isHoldingPtt])

  const sendQuickSpeech = (e: React.FormEvent) => {
    e.preventDefault()
    if (!quickSpeech.trim() || !wsRef.current) return
    wsRef.current.send(
      JSON.stringify({ type: 'text_utterance', text: quickSpeech.trim() })
    )
    setQuickSpeech('')
  }

  const rollD20 = () => {
    if (!wsRef.current) return
    const reqForMe =
      state?.activeDiceRequest?.playerId === me?.id ? state?.activeDiceRequest : null
    wsRef.current.send(
      JSON.stringify({
        type: 'roll_d20',
        stat: reqForMe ? reqForMe.stat : selectedStat,
        advantageMode: reqForMe ? reqForMe.advantageMode : advantageMode,
      })
    )
  }

  const burnCoinReroll = () => {
    if (!wsRef.current) return
    wsRef.current.send(JSON.stringify({ type: 'burn_coin_reroll' }))
  }

  const useAbility = (abilityId: string) => {
    wsRef.current?.send(JSON.stringify({ type: 'use_ability', abilityId }))
  }

  const sendSecretWhisper = (e: React.FormEvent) => {
    e.preventDefault()
    if (!whisperText.trim() || !wsRef.current) return
    wsRef.current.send(
      JSON.stringify({ type: 'secret_whisper', text: whisperText.trim() })
    )
    setWhisperText('')
  }

  const sendSpotEasterEgg = (e: React.FormEvent) => {
    e.preventDefault()
    if (!eggGuess.trim() || !wsRef.current) return
    wsRef.current.send(
      JSON.stringify({ type: 'spot_easter_egg', text: eggGuess.trim() })
    )
    setEggGuess('')
  }

  const toggleAfk = () => {
    wsRef.current?.send(JSON.stringify({ type: 'toggle_afk' }))
  }

  const leaveCharacter = () => {
    stopCameraStream()
    window.localStorage.removeItem(storageKey)
    setPlayerId(null)
    setForceRegenerate(true)
    setSelfieDataUrl(null)
    setCharacterName('')
    setMyLastRoll(null)
  }

  // Screen 1: Zero-Friction Selfie Onboarding (1 step, 10-15s parallel forge)
  if (!playerId || !me) {
    return (
      <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center px-4 py-6">
        <div className="tavern-panel relative overflow-hidden rounded-3xl p-5">
          <div className="flex items-center justify-between">
            <p className="text-xs font-extrabold tracking-widest text-amber-400 uppercase">
              Бесконечный стол • ПЧК
            </p>
            {state?.currentScene?.name && (
              <span className="max-w-[180px] truncate rounded-full bg-stone-900/90 px-2.5 py-0.5 text-[10px] font-semibold text-amber-200/85 ring-1 ring-amber-300/20">
                Сцена: {state.currentScene.name}
              </span>
            )}
          </div>
          <h1 className="font-display mt-1 text-3xl font-bold text-amber-50">
            Ворваться по селфи
          </h1>
          <p className="mt-1 text-xs text-stone-300">
            Сделай селфи — через ~12 секунд твой узнаваемый шарж ПЧК появится на ТВ, а Мастер вплетёт тебя прямо в идущую сцену!
          </p>

          {joining ? (
            <div
              id="onboarding-forging-loader"
              className="mt-6 flex flex-col items-center rounded-2xl border border-amber-400/30 bg-stone-950/90 px-5 py-8 text-center"
            >
              <div className="relative flex h-28 w-28 items-center justify-center">
                <div className="absolute inset-0 animate-spin rounded-full border-3 border-amber-500/20 border-t-amber-400" />
                {selfieDataUrl ? (
                  <img
                    src={selfieDataUrl}
                    alt="Твоё селфи"
                    className="h-24 w-24 rounded-full object-cover ring-2 ring-amber-300/50"
                  />
                ) : (
                  <div className="flex h-24 w-24 items-center justify-center rounded-full bg-stone-900 text-3xl">
                    🎭
                  </div>
                )}
              </div>
              <p className="font-display mt-4 text-lg font-bold text-amber-200">
                {FORGING_JOKES[joinJokeIdx]}
              </p>
              <p className="mt-1.5 text-xs text-stone-400">
                Режиссёр куёт карточку и рисует портрет ({joinElapsedSec} сек) • Основная игра за столом не тормозит
              </p>
            </div>
          ) : (
            <form onSubmit={handleJoin} className="mt-4 space-y-4">
              {/* Step 1: Selfie Camera or Photo Picker */}
              <div className="rounded-2xl border border-stone-800 bg-stone-950/75 p-3.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-extrabold text-amber-200">
                    1. Селфи для шарж-портрета ПЧК
                  </span>
                  {selfieDataUrl && (
                    <button
                      id="btn-clear-selfie"
                      type="button"
                      onClick={() => setSelfieDataUrl(null)}
                      className="inline-flex items-center gap-1 text-[11px] font-semibold text-stone-400 hover:text-red-300"
                    >
                      <Trash2 className="h-3 w-3" /> Убрать
                    </button>
                  )}
                </div>

                <input
                  ref={fileInputRef}
                  id="input-selfie-file"
                  type="file"
                  accept="image/*"
                  capture="user"
                  onChange={handleGalleryFile}
                  className="hidden"
                />

                {cameraOpen ? (
                  <div className="mt-2.5 space-y-2.5">
                    <div className="relative mx-auto aspect-square w-52 overflow-hidden rounded-2xl border-2 border-amber-400 bg-black">
                      <video
                        ref={videoRef}
                        autoPlay
                        playsInline
                        muted
                        className="h-full w-full -scale-x-100 object-cover"
                      />
                    </div>
                    <div className="flex gap-2">
                      <button
                        id="btn-capture-selfie"
                        type="button"
                        onClick={captureFromVideo}
                        className="flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-amber-500 py-2.5 text-xs font-extrabold text-stone-950"
                      >
                        <Camera className="h-4 w-4" /> Сфоткать!
                      </button>
                      <button
                        type="button"
                        onClick={stopCameraStream}
                        className="rounded-xl bg-stone-800 px-3.5 py-2.5 text-xs font-bold text-stone-300"
                      >
                        Отмена
                      </button>
                    </div>
                  </div>
                ) : selfieDataUrl ? (
                  <div className="mt-2.5 flex items-center gap-3.5">
                    <img
                      id="selfie-preview-img"
                      src={selfieDataUrl}
                      alt="Селфи игрока"
                      className="h-20 w-20 shrink-0 rounded-2xl border-2 border-amber-400 object-cover shadow-md"
                    />
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <p className="text-xs font-bold text-emerald-300">
                        ✓ Лицо поймано! Nano Banana 3 сохранит твои черты в шарже.
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        <button
                          type="button"
                          onClick={() => void openFrontCamera()}
                          className="inline-flex items-center gap-1 rounded-lg bg-stone-800 px-2.5 py-1.5 text-[11px] font-bold text-stone-200"
                        >
                          <RefreshCw className="h-3 w-3" /> Переснять
                        </button>
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="inline-flex items-center gap-1 rounded-lg bg-stone-800 px-2.5 py-1.5 text-[11px] font-bold text-stone-200"
                        >
                          <ImagePlus className="h-3 w-3" /> Другое фото
                        </button>
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="mt-2.5 grid grid-cols-2 gap-2">
                    <button
                      id="btn-open-camera"
                      type="button"
                      onClick={() => void openFrontCamera()}
                      className="flex items-center justify-center gap-1.5 rounded-xl bg-amber-500/20 px-3 py-3 text-xs font-extrabold text-amber-200 ring-1 ring-amber-400/50 transition hover:bg-amber-500/30"
                    >
                      <Camera className="h-4 w-4 text-amber-400" /> Камера селфи
                    </button>
                    <button
                      id="btn-upload-selfie"
                      type="button"
                      onClick={() => fileInputRef.current?.click()}
                      className="flex items-center justify-center gap-1.5 rounded-xl bg-stone-800/90 px-3 py-3 text-xs font-bold text-stone-200 transition hover:bg-stone-700"
                    >
                      <ImagePlus className="h-4 w-4 text-amber-300" /> Фото / Галерея
                    </button>
                  </div>
                )}

                {cameraError && (
                  <p className="mt-2 text-[11px] text-amber-300">{cameraError}</p>
                )}
              </div>

              {/* Step 2: Real Name & Optional Character Name */}
              <div className="grid grid-cols-2 gap-2.5">
                <div>
                  <label
                    htmlFor="input-real-name"
                    className="block text-xs font-bold text-stone-300"
                  >
                    Твоё имя
                  </label>
                  <input
                    id="input-real-name"
                    type="text"
                    required
                    value={realName}
                    onChange={(e) => setRealName(e.target.value)}
                    placeholder="Рома"
                    className="mt-1 w-full rounded-xl border border-stone-700 bg-stone-950/90 px-3 py-2.5 text-sm text-amber-50 focus:border-amber-400 focus:outline-none"
                  />
                </div>

                <div>
                  <label
                    htmlFor="input-character-name"
                    className="block text-xs font-bold text-stone-300"
                  >
                    Имя героя (опц.)
                  </label>
                  <input
                    id="input-character-name"
                    type="text"
                    value={characterName}
                    onChange={(e) => setCharacterName(e.target.value)}
                    placeholder="Витя Мамонтов"
                    className="mt-1 w-full rounded-xl border border-stone-700 bg-stone-950/90 px-3 py-2.5 text-sm text-amber-50 focus:border-amber-400 focus:outline-none"
                  />
                </div>
              </div>

              {/* Step 3: 1-2 Vibe Chips */}
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold text-stone-300">
                    Вайб героя (выбери 1–2 тега)
                  </span>
                  <span className="text-[10px] text-stone-400">
                    Выбрано: {selectedTags.length}/2
                  </span>
                </div>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  {VIBE_CHIPS.map((chip) => {
                    const active = selectedTags.includes(chip.tag)
                    return (
                      <button
                        key={chip.tag}
                        type="button"
                        onClick={() => toggleVibeTag(chip.tag)}
                        className={`flex items-center gap-2 rounded-xl px-2.5 py-2 text-left transition ${
                          active
                            ? 'bg-amber-500/20 text-amber-100 ring-2 ring-amber-400'
                            : 'bg-stone-900/80 text-stone-300 hover:bg-stone-800'
                        }`}
                      >
                        <span className="text-base">{chip.emoji}</span>
                        <div className="min-w-0">
                          <p className="truncate text-xs font-extrabold">{chip.tag}</p>
                          <p className="truncate text-[10px] text-stone-400">{chip.hint}</p>
                        </div>
                      </button>
                    )
                  })}
                </div>
              </div>

              <button
                id="btn-join-dungeon"
                type="submit"
                disabled={joining}
                className="mt-1 flex w-full items-center justify-center gap-2 rounded-2xl bg-amber-500 py-3.5 text-sm font-extrabold text-stone-950 shadow-lg transition hover:bg-amber-400 disabled:opacity-50"
              >
                <Sparkles className="h-4 w-4" />
                Ворваться в подземелье
              </button>
            </form>
          )}
        </div>
      </main>
    )
  }

  // Screen 2: Active Mobile Controller
  const otherSpeaker =
    state?.floor.activeSpeakerId && state.floor.activeSpeakerId !== me.id
      ? state.floor.activeCharacterName || 'Другой герой'
      : null
  const isHardLockedByOther =
    Boolean(otherSpeaker) && state?.hostSettings.floorMode === 'hard_lock'
  const iAmOnAir = state?.floor.activeSpeakerId === me.id || isHoldingPtt
  const activeReqForMe =
    state?.activeDiceRequest?.playerId === me.id ? state.activeDiceRequest : null
  const canBurnCoin =
    Boolean(myLastRoll) &&
    myLastRoll?.playerId === me.id &&
    Boolean(myLastRoll?.canBurnCoinReroll) &&
    me.goldCoins > 0
  const hpPct = Math.max(0, Math.min(100, Math.round((me.hp / me.maxHp) * 100)))

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-between px-4 py-4">
      {/* Top Character Bar */}
      <header className="tavern-panel rounded-2xl p-3.5">
        <div className="flex items-center gap-3">
          <img
            src={me.portraitUrl}
            alt={me.characterName}
            className="h-14 w-14 rounded-xl border border-amber-200/30 object-cover"
          />
          <div className="min-w-0 flex-1">
            <div className="flex items-center justify-between gap-2">
              <h1 className="font-display truncate text-lg font-bold text-amber-50">
                {me.characterName}
              </h1>
              <span
                className={`h-2.5 w-2.5 shrink-0 rounded-full ${
                  wsConnected ? 'bg-emerald-400' : 'bg-red-500'
                }`}
                title={wsConnected ? 'Пульт подключен' : 'Нет связи'}
              />
            </div>
            <p className="truncate text-xs text-stone-400">{me.raceClass}</p>

            <div className="mt-2 flex items-center gap-2.5">
              <div className="h-2 flex-1 overflow-hidden rounded-full bg-stone-800">
                <div
                  style={{ width: `${hpPct}%` }}
                  className="h-full rounded-full bg-red-500 transition-all"
                />
              </div>
              <span className="font-mono-num text-xs font-bold text-stone-200">
                {me.hp}/{me.maxHp}
              </span>
              <span className="font-mono-num inline-flex items-center gap-0.5 rounded-md bg-stone-800 px-1.5 py-0.5 text-xs font-bold text-stone-200">
                <Shield className="h-3 w-3 text-amber-300" /> {me.ac}
              </span>
              <span
                id="player-gold-coins"
                className="font-mono-num inline-flex items-center gap-1 rounded-md bg-amber-500/20 px-2 py-0.5 text-xs font-extrabold text-amber-300"
              >
                <Coins className="h-3.5 w-3.5" /> {me.goldCoins}
              </span>
            </div>
          </div>
        </div>
        {me.status === 'afk' && (
          <div
            id="afk-status-banner"
            className="mt-2.5 flex items-center justify-between gap-2 rounded-xl bg-amber-500/15 px-3 py-2 text-xs text-amber-200 ring-1 ring-amber-400/35"
          >
            <span className="line-clamp-2">
              🍺 <strong>Ты в AFK:</strong> {me.afkReason || 'отошёл от стола'}
            </span>
            <button
              type="button"
              onClick={toggleAfk}
              className="shrink-0 rounded-lg bg-emerald-500 px-2.5 py-1 font-extrabold text-stone-950"
            >
              Вернуться
            </button>
          </div>
        )}
      </header>

      {/* Navigation Tabs */}
      <nav className="my-3 grid grid-cols-3 gap-2">
        {(
          [
            ['actions', 'Действия'],
            ['hero', 'Герой'],
            ['whisper', 'Пасхалки и шепот'],
          ] as [MobileTab, string][]
        ).map(([tabKey, label]) => (
          <button
            key={tabKey}
            id={`tab-${tabKey}`}
            onClick={() => setActiveTab(tabKey)}
            className={`rounded-xl py-2.5 text-xs font-extrabold transition ${
              activeTab === tabKey
                ? 'bg-amber-500 text-stone-950 shadow'
                : 'tavern-panel text-stone-300'
            }`}
          >
            {label}
          </button>
        ))}
      </nav>

      {/* Center Tab Body */}
      <section className="flex-1 space-y-3.5">
        {activeTab === 'actions' && (
          <>
            {floorDeniedBanner && (
              <div
                id="floor-denied-alert"
                className="rounded-xl bg-red-950/90 px-4 py-2.5 text-center text-xs font-bold text-red-200 ring-1 ring-red-400/40"
              >
                {floorDeniedBanner}
              </div>
            )}

            {/* Giant Tactile Push-To-Talk Button */}
            <button
              id="btn-ptt-hold"
              type="button"
              onPointerDown={(e) => {
                e.preventDefault()
                void startPtt()
              }}
              onPointerUp={(e) => {
                e.preventDefault()
                stopPtt()
              }}
              onPointerLeave={() => {
                if (isHoldingPtt) stopPtt()
              }}
              onPointerCancel={() => {
                if (isHoldingPtt) stopPtt()
              }}
              className={`ptt-touch-target flex min-h-48 w-full flex-col items-center justify-center rounded-3xl px-6 py-7 text-center shadow-2xl transition active:scale-[0.99] ${
                iAmOnAir
                  ? 'bg-red-600 text-white ring-4 ring-amber-300'
                  : isHardLockedByOther
                    ? 'bg-stone-800/90 text-stone-400 ring-1 ring-stone-700'
                    : 'bg-gradient-to-b from-amber-400 to-amber-500 text-stone-950'
              }`}
            >
              {isHardLockedByOther ? (
                <>
                  <Lock className="mb-2 h-10 w-10 text-amber-400/80" />
                  <span className="font-display text-xl font-bold text-amber-100">
                    В эфире {otherSpeaker}
                  </span>
                  <span className="mt-1 text-xs text-stone-400">
                    Дождись конца реплики, чтобы зажать эфир
                  </span>
                </>
              ) : iAmOnAir ? (
                <>
                  <Mic className="mb-2 h-12 w-12 animate-pulse" />
                  <span className="font-display text-2xl font-bold">
                    ТЫ В ЭФИРЕ — ГОВОРИ!
                  </span>
                  <span className="mt-1 text-xs font-semibold text-amber-100">
                    Отпусти кнопку, чтобы передать слово Мастеру
                  </span>
                </>
              ) : (
                <>
                  <Mic className="mb-2 h-11 w-11" />
                  <span className="font-display text-2xl font-bold">
                    УДЕРЖИВАЙ И ГОВОРИ
                  </span>
                  <span className="mt-1 text-xs font-bold text-stone-900/80">
                    Пока кнопка не нажата — микрофон отключен
                  </span>
                </>
              )}
            </button>

            {micWarning && (
              <p className="text-center text-[11px] text-amber-300/85">{micWarning}</p>
            )}

            {/* Silent / No-Mic Quick Utterance Bar */}
            <form onSubmit={sendQuickSpeech} className="flex gap-2">
              <input
                id="input-quick-speech"
                type="text"
                value={quickSpeech}
                onChange={(e) => setQuickSpeech(e.target.value)}
                placeholder="Или скажи текстом Мастеру..."
                className="flex-1 rounded-xl border border-stone-700 bg-stone-900/90 px-3.5 py-2.5 text-xs text-amber-50 focus:border-amber-400 focus:outline-none"
              />
              <button
                id="btn-send-quick-speech"
                type="submit"
                className="rounded-xl bg-stone-800 px-3.5 py-2.5 text-amber-300 hover:bg-stone-700"
              >
                <Send className="h-4 w-4" />
              </button>
            </form>

            {/* Dice Roll Panel */}
            <div className="tavern-panel rounded-2xl p-4">
              {activeReqForMe ? (
                <div className="mb-3 rounded-xl bg-amber-500/20 px-3 py-2 text-center ring-1 ring-amber-400">
                  <p className="text-[11px] font-extrabold text-amber-300 uppercase">
                    Мастер ждет твой бросок!
                  </p>
                  <p className="text-sm font-bold text-amber-50">
                    {activeReqForMe.statLabel} • DC {activeReqForMe.dc}
                  </p>
                  <p className="text-xs text-stone-300">{activeReqForMe.reason}</p>
                </div>
              ) : (
                <div className="mb-3 space-y-2">
                  <div className="grid grid-cols-6 gap-1">
                    {(Object.keys(STAT_META) as StatKey[]).map((sk) => (
                      <button
                        key={sk}
                        type="button"
                        onClick={() => setSelectedStat(sk)}
                        className={`rounded-lg py-1.5 text-[11px] font-extrabold ${
                          selectedStat === sk
                            ? 'bg-amber-500 text-stone-950'
                            : 'bg-stone-800/85 text-stone-300'
                        }`}
                      >
                        {STAT_META[sk].short}
                      </button>
                    ))}
                  </div>
                  <div className="grid grid-cols-3 gap-1.5 text-[11px]">
                    {(
                      [
                        ['normal', 'Обычный d20'],
                        ['advantage', 'Преимущество'],
                        ['disadvantage', 'Помеха'],
                      ] as [AdvantageMode, string][]
                    ).map(([mode, label]) => (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => setAdvantageMode(mode)}
                        className={`rounded-lg py-1 font-bold ${
                          advantageMode === mode
                            ? 'bg-amber-500/25 text-amber-200 ring-1 ring-amber-400/50'
                            : 'bg-stone-900 text-stone-400'
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <button
                id="btn-roll-d20"
                type="button"
                onClick={rollD20}
                className={`flex w-full items-center justify-center gap-2 rounded-xl py-3.5 text-sm font-extrabold transition ${
                  activeReqForMe
                    ? 'animate-pulse bg-amber-400 text-stone-950 shadow-lg'
                    : 'bg-stone-800 text-amber-200 hover:bg-stone-700'
                }`}
              >
                <Dices className="h-5 w-5" />
                {activeReqForMe
                  ? `КИНУТЬ D20 (${activeReqForMe.statLabel} DC ${activeReqForMe.dc})`
                  : `Кинуть d20 (${STAT_META[selectedStat].label})`}
              </button>

              {myLastRoll && (
                <div
                  id="player-last-roll-summary"
                  className="mt-2.5 flex items-center justify-between rounded-xl bg-stone-950/75 px-3 py-2 text-xs"
                >
                  <span className="text-stone-300">
                    Последний бросок ({myLastRoll.statLabel}):
                  </span>
                  <span className="font-mono-num font-extrabold text-amber-300">
                    [{myLastRoll.chosenDie}] {myLastRoll.modifier >= 0 ? `+${myLastRoll.modifier}` : myLastRoll.modifier} = {myLastRoll.total}
                  </span>
                </div>
              )}

              {canBurnCoin && (
                <button
                  id="btn-burn-coin"
                  type="button"
                  onClick={burnCoinReroll}
                  className="mt-2.5 flex w-full items-center justify-center gap-2 rounded-xl bg-amber-500 py-3 text-xs font-extrabold text-stone-950 shadow"
                >
                  <Coins className="h-4 w-4" /> Сжечь Золотую монету (Перебросить d20!)
                </button>
              )}
            </div>
          </>
        )}

        {activeTab === 'hero' && (
          <div className="space-y-3">
            {/* 6 Stats Grid */}
            <div className="tavern-panel grid grid-cols-3 gap-2 rounded-2xl p-3.5">
              {(Object.keys(STAT_META) as StatKey[]).map((sk) => {
                const mod = me.stats[sk]
                return (
                  <div
                    key={sk}
                    className="rounded-xl bg-stone-900/85 p-2.5 text-center"
                  >
                    <p className="text-[10px] font-bold text-stone-400 uppercase">
                      {STAT_META[sk].label}
                    </p>
                    <p className="font-mono-num mt-0.5 text-lg font-extrabold text-amber-300">
                      {mod >= 0 ? `+${mod}` : mod}
                    </p>
                  </div>
                )
              })}
            </div>

            {/* Backstory & Flaw */}
            <div className="tavern-panel rounded-2xl p-4 text-xs">
              <p className="font-bold text-amber-300 uppercase">Легенда героя</p>
              <p className="mt-1 leading-relaxed text-stone-200">{me.backstory}</p>
              <p className="mt-2 text-stone-400">
                <strong className="text-red-300">Слабость:</strong> {me.flaw}
              </p>
            </div>

            {/* Abilities */}
            <div className="tavern-panel space-y-2 rounded-2xl p-4">
              <p className="text-xs font-bold text-amber-300 uppercase">
                Фирменные способности
              </p>
              {me.abilities.map((ab) => (
                <div
                  key={ab.id}
                  className="flex items-center justify-between gap-3 rounded-xl bg-stone-900/85 p-3"
                >
                  <div className="min-w-0">
                    <p className="text-xs font-extrabold text-amber-50">{ab.name}</p>
                    <p className="mt-0.5 text-[11px] text-stone-400">{ab.description}</p>
                  </div>
                  <button
                    type="button"
                    disabled={ab.charges <= 0}
                    onClick={() => useAbility(ab.id)}
                    className="font-mono-num shrink-0 rounded-lg bg-amber-500 px-2.5 py-1.5 text-xs font-extrabold text-stone-950 disabled:opacity-35"
                  >
                    {ab.charges}/{ab.maxCharges}
                  </button>
                </div>
              ))}
            </div>

            {/* Inventory */}
            <div className="tavern-panel rounded-2xl p-4">
              <p className="text-xs font-bold text-amber-300 uppercase">В карманах</p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {me.inventory.map((item) => (
                  <span
                    key={item}
                    className="rounded-lg bg-stone-900 px-2.5 py-1 text-xs text-stone-200"
                  >
                    {item}
                  </span>
                ))}
              </div>
            </div>
          </div>
        )}

        {activeTab === 'whisper' && (
          <div className="space-y-3">
            {/* Pop-Culture Easter-Egg Hunter (+1 Gold Coin) */}
            <form
              onSubmit={sendSpotEasterEgg}
              className="tavern-panel space-y-2.5 rounded-2xl p-4 ring-1 ring-amber-400/25"
            >
              <p className="flex items-center gap-1.5 text-xs font-extrabold text-amber-300 uppercase">
                <Sparkles className="h-4 w-4" /> Нашёл пасхалку на ТВ! (+1 монета)
              </p>
              <p className="text-[11px] text-stone-300">
                В каждом кадре спрятаны отсылки к кино, сериалам, мемам, живописи, музыке и играм. Заметил фишечку? Напиши и получи Золотую монету!
              </p>
              <div className="flex gap-2">
                <input
                  id="input-spot-easter-egg"
                  type="text"
                  value={eggGuess}
                  onChange={(e) => setEggGuess(e.target.value)}
                  placeholder="Например: Хайзенберг, кот с салатом, Шрек, Portal..."
                  className="flex-1 rounded-xl border border-stone-700 bg-stone-950 px-3 py-2.5 text-xs text-amber-50 focus:border-amber-400 focus:outline-none"
                />
                <button
                  id="btn-spot-easter-egg"
                  type="submit"
                  className="rounded-xl bg-amber-500 px-3.5 py-2.5 text-xs font-extrabold text-stone-950 shadow"
                >
                  Заявить!
                </button>
              </div>
              {eggFeedbackNote && (
                <p
                  id="easter-egg-feedback-banner"
                  className={`rounded-lg px-2.5 py-1.5 text-center text-xs font-bold ${
                    eggFeedbackNote.ok
                      ? 'bg-emerald-950/90 text-emerald-300 ring-1 ring-emerald-400/40'
                      : 'bg-stone-900 text-amber-200'
                  }`}
                >
                  {eggFeedbackNote.text}
                </p>
              )}
            </form>

            <form
              onSubmit={sendSecretWhisper}
              className="tavern-panel space-y-2.5 rounded-2xl p-4"
            >
              <p className="flex items-center gap-1.5 text-xs font-extrabold text-amber-300 uppercase">
                <MessageSquareLock className="h-4 w-4" /> Шепнуть Мастеру тайно
              </p>
              <p className="text-[11px] text-stone-400">
                Остальные игроки за столом не увидят это сообщение — Мастер скрытно вплетет твою пакость в сюжет.
              </p>
              <textarea
                id="input-secret-whisper"
                rows={3}
                value={whisperText}
                onChange={(e) => setWhisperText(e.target.value)}
                placeholder="Например: Пока они спорят с эльфом, я тихонько ворую у него печать..."
                className="w-full rounded-xl border border-stone-700 bg-stone-950 p-3 text-xs text-amber-50 focus:border-amber-400 focus:outline-none"
              />
              <button
                id="btn-send-whisper"
                type="submit"
                className="w-full rounded-xl bg-amber-500 py-2.5 text-xs font-extrabold text-stone-950"
              >
                Отправить тайный шепот
              </button>
              {whisperSentNote && (
                <p className="text-center text-xs font-bold text-emerald-300">
                  {whisperSentNote}
                </p>
              )}
            </form>

            {/* Handouts Archive */}
            <div className="tavern-panel space-y-2.5 rounded-2xl p-4">
              <p className="flex items-center gap-1.5 text-xs font-extrabold text-amber-300 uppercase">
                <ScrollText className="h-4 w-4" /> Вынесенные карточки-реквизит
              </p>
              {state?.handoutHistory.length ? (
                state.handoutHistory.map((h) => (
                  <div key={h.id} className="parchment-card rounded-xl p-3.5">
                    <p className="font-display text-sm font-bold">{h.title}</p>
                    <p className="mt-1.5 text-xs whitespace-pre-line">{h.bodyText}</p>
                  </div>
                ))
              ) : (
                <p className="text-xs text-stone-400">Пока реквизит на стол не выносили.</p>
              )}
            </div>
          </div>
        )}
      </section>

      {/* Bottom AFK / Switch Footer */}
      <footer className="mt-4 flex items-center justify-between gap-2 pt-2">
        <button
          id="btn-toggle-afk"
          type="button"
          onClick={toggleAfk}
          className="tavern-panel flex flex-1 items-center justify-center gap-1.5 rounded-xl py-2.5 text-xs font-bold text-stone-200"
        >
          {me.status === 'afk' ? (
            <>
              <UserCheck className="h-4 w-4 text-emerald-400" /> Вернуться за стол
            </>
          ) : (
            <>
              <Coffee className="h-4 w-4 text-amber-300" /> Отойти (AFK)
            </>
          )}
        </button>
        <button
          id="btn-switch-hero"
          type="button"
          onClick={leaveCharacter}
          className="rounded-xl bg-stone-900 px-3 py-2.5 text-xs font-semibold text-stone-400 hover:text-stone-200"
        >
          Новый герой
        </button>
      </footer>
    </main>
  )
}
