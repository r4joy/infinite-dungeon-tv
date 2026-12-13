import { AnimatePresence, motion } from 'framer-motion'
import type { DiceRollRequest, DiceRollResult } from '../types/game'

interface D20OverlayProps {
  activeRequest?: DiceRollRequest | null
  visibleResult?: DiceRollResult | null
  onDismissResult: () => void
}

export function D20Overlay({ activeRequest, visibleResult, onDismissResult }: D20OverlayProps) {
  return (
    <div className="pointer-events-none fixed inset-0 z-30 flex items-center justify-center px-6">
      <AnimatePresence mode="wait">
        {visibleResult ? (
          <motion.div
            key={visibleResult.rollId}
            id="table-dice-result-modal"
            initial={{ opacity: 0, scale: 0.72, y: 24 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.86, y: -16 }}
            transition={{ type: 'spring', stiffness: 320, damping: 24 }}
            onClick={onDismissResult}
            className="pointer-events-auto tavern-panel relative w-full max-w-md cursor-pointer rounded-2xl p-6 text-center"
          >
            {visibleResult.usedGoldCoin && (
              <div className="mb-2 inline-block rounded-full bg-amber-500/20 px-3 py-1 text-xs font-bold tracking-wider text-amber-300 uppercase">
                Переброс за Золотую монету
              </div>
            )}

            <p className="text-xs font-semibold tracking-widest text-amber-200/75 uppercase">
              {visibleResult.characterName} • {visibleResult.statLabel}
              {visibleResult.dc ? ` • Сложность DC ${visibleResult.dc}` : ''}
            </p>
            <p className="mt-1 text-sm text-stone-300">{visibleResult.reason}</p>

            {/* 20-sided icosahedron emblem */}
            <div className="my-5 flex items-center justify-center">
              <motion.div
                initial={{ rotate: -190, scale: 0.6 }}
                animate={{ rotate: 0, scale: 1 }}
                transition={{ type: 'spring', stiffness: 220, damping: 16 }}
                className="relative flex h-32 w-32 items-center justify-center"
              >
                <svg viewBox="0 0 120 120" className="h-full w-full drop-shadow-2xl">
                  <polygon
                    points="60,6 108,34 108,86 60,114 12,86 12,34"
                    fill={
                      visibleResult.isCritSuccess
                        ? 'hsl(41, 92%, 46%)'
                        : visibleResult.isCritFail
                          ? 'hsl(6, 74%, 40%)'
                          : 'hsl(24, 26%, 18%)'
                    }
                    stroke={
                      visibleResult.isCritSuccess
                        ? 'hsl(46, 98%, 75%)'
                        : visibleResult.isCritFail
                          ? 'hsl(6, 86%, 68%)'
                          : 'hsl(39, 78%, 62%)'
                    }
                    strokeWidth="3.5"
                  />
                  <polygon
                    points="60,18 95,82 25,82"
                    fill="none"
                    stroke="rgba(255,240,210,0.24)"
                    strokeWidth="1.6"
                  />
                </svg>
                <span className="font-mono-num absolute text-4xl font-bold text-amber-50">
                  {visibleResult.chosenDie}
                </span>
              </motion.div>
            </div>

            <div className="font-mono-num text-lg font-semibold text-stone-200">
              d20 ({visibleResult.rawRolls.join(' / ')}) {visibleResult.modifier >= 0 ? `+ ${visibleResult.modifier}` : `- ${Math.abs(visibleResult.modifier)}`} ={' '}
              <span className="text-2xl font-bold text-amber-300">{visibleResult.total}</span>
            </div>

            {visibleResult.isCritSuccess && (
              <div className="mt-3 rounded-xl bg-emerald-500/20 py-2 font-display text-xl font-bold text-emerald-300">
                НАТУРАЛЬНАЯ 20 — ЭПИЧЕСКИЙ УСПЕХ!
              </div>
            )}
            {visibleResult.isCritFail && (
              <div className="mt-3 rounded-xl bg-red-600/25 py-2 font-display text-xl font-bold text-red-300">
                КРИТИЧЕСКАЯ ЕДИНИЦА — ПОЗОР ВЕКА!
              </div>
            )}
            {!visibleResult.isCritSuccess && !visibleResult.isCritFail && visibleResult.success !== null && visibleResult.success !== undefined && (
              <div
                className={`mt-3 rounded-xl py-1.5 font-display text-lg font-bold ${
                  visibleResult.success
                    ? 'bg-emerald-500/15 text-emerald-300'
                    : 'bg-red-500/15 text-red-300'
                }`}
              >
                {visibleResult.success ? 'ПРОВЕРКА ПРОЙДЕНА' : 'ПРОВАЛ ПРОВЕРКИ'}
              </div>
            )}
          </motion.div>
        ) : activeRequest ? (
          <motion.div
            key={activeRequest.requestId}
            id="table-dice-request-banner"
            initial={{ opacity: 0, y: -24, scale: 0.94 }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, y: -16 }}
            className="tavern-panel pointer-events-auto max-w-lg rounded-2xl px-7 py-5 text-center"
          >
            <p className="text-xs font-bold tracking-widest text-amber-400 uppercase">
              Мастер требует бросок d20
            </p>
            <h2 className="font-display mt-1 text-2xl font-bold text-amber-50">
              {activeRequest.playerName}: {activeRequest.statLabel} (DC {activeRequest.dc})
            </h2>
            <p className="mt-1.5 text-sm text-stone-300">{activeRequest.reason}</p>
            <p className="mt-3 text-xs text-amber-200/70">
              Кнопка броска уже горит на телефоне героя
            </p>
          </motion.div>
        ) : null}
      </AnimatePresence>
    </div>
  )
}
