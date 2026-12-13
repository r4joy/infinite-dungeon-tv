import { useState } from 'react'
import { Pause, Play, RotateCcw, KeyRound, X } from 'lucide-react'
import type {
  ActorRuntimeInfo,
  ActorVoiceName,
  FloorMode,
  HostSettings,
  ToxicityLevel,
} from '../types/game'

interface HostSettingsDrawerProps {
  settings: HostSettings
  actor: ActorRuntimeInfo
  caCertDownloadUrl?: string
  onUpdate: (patch: Partial<HostSettings> & { geminiApiKey?: string }) => Promise<void>
  onResetCampaign: () => Promise<void>
  onClose: () => void
}

export function HostSettingsDrawer({
  settings,
  actor,
  caCertDownloadUrl,
  onUpdate,
  onResetCampaign,
  onClose,
}: HostSettingsDrawerProps) {
  const [apiKeyInput, setApiKeyInput] = useState('')
  const [savingKey, setSavingKey] = useState(false)

  const handleSaveKey = async () => {
    if (!apiKeyInput.trim()) return
    setSavingKey(true)
    await onUpdate({ geminiApiKey: apiKeyInput.trim(), forceDemoMode: false })
    setApiKeyInput('')
    setSavingKey(false)
  }

  return (
    <div
      id="host-settings-drawer"
      className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-xs"
    >
      <div className="tavern-panel flex h-full w-full max-w-md flex-col justify-between overflow-y-auto p-6">
        <div className="space-y-6">
          <div className="flex items-center justify-between border-b border-amber-200/15 pb-4">
            <div>
              <span className="text-xs font-bold tracking-widest text-amber-400 uppercase">
                Панель Хоста
              </span>
              <h2 className="font-display text-2xl font-bold text-amber-50">Настройки стола</h2>
            </div>
            <button
              id="btn-close-host-settings"
              onClick={onClose}
              className="rounded-lg bg-stone-800 p-2 text-stone-300 hover:bg-stone-700"
            >
              <X className="h-5 w-5" />
            </button>
          </div>

          {/* Actor Status & Pause */}
          <div className="rounded-xl bg-stone-900/75 p-4">
            <div className="flex items-center justify-between">
              <div>
                <p className="text-xs font-semibold text-stone-400">Голосовой Актер</p>
                <p className="text-sm font-bold text-amber-100">
                  {actor.mode === 'gemini_live' ? `Live API (${actor.model})` : 'Демо-Актер ПЧК'}
                </p>
                {actor.statusNote && (
                  <p className="mt-0.5 text-xs text-stone-400">{actor.statusNote}</p>
                )}
              </div>
              <button
                id="btn-pause-master"
                onClick={() => onUpdate({ masterPaused: !settings.masterPaused })}
                className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold transition ${
                  settings.masterPaused
                    ? 'bg-emerald-600 text-white hover:bg-emerald-500'
                    : 'bg-amber-500 text-stone-950 hover:bg-amber-400'
                }`}
              >
                {settings.masterPaused ? (
                  <>
                    <Play className="h-3.5 w-3.5" /> Возобновить
                  </>
                ) : (
                  <>
                    <Pause className="h-3.5 w-3.5" /> Пауза Мастера
                  </>
                )}
              </button>
            </div>

            <label className="mt-3 flex cursor-pointer items-center justify-between border-t border-stone-800 pt-3 text-xs text-stone-300">
              <span>Актерская модуляция тембра и NPC (Affective Dialog)</span>
              <input
                id="toggle-affective-dialog"
                type="checkbox"
                checked={settings.affectiveDialog ?? true}
                onChange={(e) => onUpdate({ affectiveDialog: e.target.checked })}
                className="h-4 w-4 accent-amber-500"
              />
            </label>

            <div className="mt-3 border-t border-stone-800 pt-3">
              <p className="mb-1.5 text-[11px] font-bold text-stone-400">
                Базовый тембр Мастера (Live Affective Audio)
              </p>
              <div className="grid grid-cols-2 gap-1.5">
                {(
                  [
                    ['Charon', 'Charon (Бархатный баритон Бреганова)'],
                    ['Orus', 'Orus (Плотный бас-баритон)'],
                    ['Fenrir', 'Fenrir (Хрипловатый драйв)'],
                    ['Puck', 'Puck (Быстрый игровой тенор)'],
                  ] as [ActorVoiceName, string][]
                ).map(([vKey, vLabel]) => (
                  <button
                    key={vKey}
                    id={`btn-voice-${vKey}`}
                    type="button"
                    onClick={() => onUpdate({ actorVoice: vKey })}
                    className={`rounded-lg px-2.5 py-1.5 text-left text-[11px] font-bold transition ${
                      (settings.actorVoice || 'Charon') === vKey
                        ? 'bg-amber-500 text-stone-950'
                        : 'bg-stone-800/85 text-stone-300 hover:bg-stone-700'
                    }`}
                  >
                    {vLabel}
                  </button>
                ))}
              </div>
            </div>

            <label className="mt-3 flex cursor-pointer items-center justify-between border-t border-stone-800 pt-3 text-xs text-stone-300">
              <span>Демо-режим (без траты токенов API)</span>
              <input
                id="toggle-demo-mode"
                type="checkbox"
                checked={settings.forceDemoMode}
                onChange={(e) => onUpdate({ forceDemoMode: e.target.checked })}
                className="h-4 w-4 accent-amber-500"
              />
            </label>
          </div>

          {/* Volumes */}
          <div className="space-y-3">
            <div>
              <div className="flex justify-between text-xs font-semibold text-stone-300">
                <span>Громкость голоса Мастера</span>
                <span className="font-mono-num">{Math.round(settings.voiceVolume * 100)}%</span>
              </div>
              <input
                id="slider-voice-volume"
                type="range"
                min={0}
                max={1.4}
                step={0.05}
                value={settings.voiceVolume}
                onChange={(e) => onUpdate({ voiceVolume: Number(e.target.value) })}
                className="mt-1 w-full accent-amber-500"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs font-semibold text-stone-300">
                <span>Фоновая музыка (с авто-приглушением 60% при PTT)</span>
                <span className="font-mono-num">{Math.round(settings.musicVolume * 100)}%</span>
              </div>
              <input
                id="slider-music-volume"
                type="range"
                min={0}
                max={1}
                step={0.05}
                value={settings.musicVolume}
                onChange={(e) => onUpdate({ musicVolume: Number(e.target.value) })}
                className="mt-1 w-full accent-amber-500"
              />
            </div>
          </div>

          {/* Toxicity / Humor Level */}
          <div>
            <p className="mb-2 text-xs font-bold tracking-wider text-stone-400 uppercase">
              Уровень токсичности и 18+ юмора
            </p>
            <div className="grid grid-cols-3 gap-2">
              {(
                [
                  ['soft', 'Мягкий'],
                  ['standard', 'ПЧК-стандарт'],
                  ['trash', 'Полный трэш'],
                ] as [ToxicityLevel, string][]
              ).map(([val, label]) => (
                <button
                  key={val}
                  id={`btn-toxicity-${val}`}
                  onClick={() => onUpdate({ toxicityLevel: val })}
                  className={`rounded-xl px-2.5 py-2 text-xs font-bold transition ${
                    settings.toxicityLevel === val
                      ? 'bg-amber-500 text-stone-950'
                      : 'bg-stone-800/85 text-stone-300 hover:bg-stone-700'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Floor Control Mode */}
          <div>
            <p className="mb-2 text-xs font-bold tracking-wider text-stone-400 uppercase">
              Режим микрофонов стола (Floor Control)
            </p>
            <div className="grid grid-cols-1 gap-2">
              {(
                [
                  ['hard_lock', 'Жесткий мьютекс (кто первый зажал PTT — того эфир)'],
                  ['soft_takeover', 'Мягкий перехват эфира'],
                  ['open_table', 'Свободный микрофон (для игры вдвоем на диване)'],
                ] as [FloorMode, string][]
              ).map(([val, label]) => (
                <button
                  key={val}
                  id={`btn-floor-${val}`}
                  onClick={() => onUpdate({ floorMode: val })}
                  className={`rounded-xl px-3 py-2 text-left text-xs font-semibold transition ${
                    settings.floorMode === val
                      ? 'bg-amber-500/20 text-amber-200 ring-1 ring-amber-400/50'
                      : 'bg-stone-800/70 text-stone-300 hover:bg-stone-800'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* Runtime Gemini API Key Override */}
          <div className="rounded-xl bg-stone-900/75 p-4">
            <p className="flex items-center gap-1.5 text-xs font-bold text-amber-200">
              <KeyRound className="h-3.5 w-3.5" /> Быстрая смена GEMINI_API_KEY
            </p>
            <div className="mt-2 flex gap-2">
              <input
                id="input-runtime-api-key"
                type="password"
                value={apiKeyInput}
                onChange={(e) => setApiKeyInput(e.target.value)}
                placeholder="AIzaSy..."
                className="flex-1 rounded-lg border border-stone-700 bg-stone-950 px-3 py-1.5 text-xs text-stone-100 focus:border-amber-400 focus:outline-none"
              />
              <button
                id="btn-save-api-key"
                disabled={savingKey || !apiKeyInput.trim()}
                onClick={handleSaveKey}
                className="rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-bold text-stone-950 disabled:opacity-40"
              >
                Подключить
              </button>
            </div>
          </div>
        </div>

        <div className="mt-6 space-y-2 border-t border-amber-200/15 pt-4">
          {caCertDownloadUrl && (
            <a
              href={caCertDownloadUrl}
              className="block rounded-xl bg-stone-800/80 px-4 py-2.5 text-center text-xs font-semibold text-amber-200 hover:bg-stone-700"
            >
              Скачать локальный HTTPS сертификат (Root CA для iOS/Android)
            </a>
          )}
          <button
            id="btn-reset-campaign"
            onClick={onResetCampaign}
            className="flex w-full items-center justify-center gap-2 rounded-xl bg-red-950/70 px-4 py-2.5 text-xs font-bold text-red-200 transition hover:bg-red-900/80"
          >
            <RotateCcw className="h-4 w-4" /> Новая кампания (Сбросить стол)
          </button>
        </div>
      </div>
    </div>
  )
}
