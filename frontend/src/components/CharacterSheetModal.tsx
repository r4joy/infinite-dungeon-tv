import { Shield, X } from 'lucide-react'
import { motion } from 'framer-motion'
import type { PlayerCharacter, StatKey } from '../types/game'

interface CharacterSheetModalProps {
  hero: PlayerCharacter
  onClose: () => void
}

const SHEET_STATS: { key: StatKey; label: string }[] = [
  { key: 'str', label: 'СИЛА' },
  { key: 'dex', label: 'ЛОВКОСТЬ' },
  { key: 'con', label: 'ВЫНОСЛИВОСТЬ' },
  { key: 'wis', label: 'МУДРОСТЬ' },
  { key: 'int', label: 'ИНТЕЛЛЕКТ' },
  { key: 'cha', label: 'ХАРИЗМА' },
]

/**
 * Iconic 2-column ПЧК Character Intro Sheet matching real episode cards
 * (left: warm-burlap portrait with silver AC shield, red HP heart & giant white uppercase name;
 * right: grey-stone parchment sheet with ВЕЩИ, СПОСОБНОСТИ & crimson hexagonal stat ribbons).
 */
export function CharacterSheetModal({ hero, onClose }: CharacterSheetModalProps) {
  return (
    <motion.div
      id="pck-character-sheet-modal"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      onClick={onClose}
      className="fixed inset-0 z-45 flex items-center justify-center bg-black/80 p-6 backdrop-blur-sm"
    >
      <motion.div
        initial={{ scale: 0.92, y: 18 }}
        animate={{ scale: 1, y: 0 }}
        exit={{ scale: 0.94, y: 10 }}
        onClick={(e) => e.stopPropagation()}
        className="relative grid aspect-video w-full max-w-5xl grid-cols-12 overflow-hidden rounded-2xl border-2 border-stone-800 bg-stone-950 shadow-2xl"
      >
        {/* Left Column (5/12): Warm Burlap Portrait + AC Shield + HP Heart + Giant White Name */}
        <div className="relative col-span-5 h-full overflow-hidden bg-amber-950">
          <img
            src={hero.portraitUrl}
            alt={hero.characterName}
            className="h-full w-full object-cover object-center"
          />
          <div className="pointer-events-none absolute inset-x-0 bottom-0 h-32 bg-gradient-to-t from-black/85 via-black/40 to-transparent" />

          {/* Top-Left Silver AC Shield & Glossy Red HP Heart */}
          <div className="absolute top-4 left-4 flex flex-col items-center gap-2">
            <div className="relative flex h-14 w-12 items-center justify-center">
              <Shield className="h-14 w-12 fill-stone-600 text-stone-300 drop-shadow-lg" />
              <span className="font-mono-num relative z-10 text-xl font-extrabold text-white">
                {hero.ac}
              </span>
            </div>
            <div className="flex h-12 w-12 items-center justify-center rounded-full bg-red-600 shadow-lg ring-2 ring-red-300/60">
              <span className="font-mono-num text-xl font-extrabold text-white">
                {hero.hp}
              </span>
            </div>
          </div>

          <div className="absolute inset-x-3 bottom-4 text-center">
            <p className="text-sm font-bold tracking-wide text-amber-100/90 lowercase drop-shadow">
              {hero.raceClass}
            </p>
            <h2 className="font-display mt-0.5 text-3xl leading-none font-bold tracking-wider text-white uppercase drop-shadow-lg md:text-4xl">
              {hero.characterName}
            </h2>
          </div>
        </div>

        {/* Right Column (7/12): Grey-Stone Parchment Sheet (ВЕЩИ / СТАТЫ / СПОСОБНОСТИ) */}
        <div className="relative col-span-7 flex h-full flex-col justify-between overflow-y-auto bg-[#b9b8b5] p-7 text-stone-900 shadow-inner">
          <button
            id="btn-close-character-sheet"
            onClick={onClose}
            className="absolute top-4 right-4 rounded-lg bg-stone-900/15 p-1.5 text-stone-800 hover:bg-stone-900/25"
          >
            <X className="h-5 w-5" />
          </button>

          <div className="space-y-4 border-x-2 border-stone-800/45 px-5">
            <div>
              <h3 className="font-display text-2xl font-bold tracking-wider text-[#8a231e] uppercase">
                ВЕЩИ:
              </h3>
              <ul className="mt-1.5 space-y-1 text-xs font-bold text-stone-800">
                {hero.inventory.map((item) => (
                  <li key={item} className="flex items-start gap-2">
                    <span className="mt-1 inline-block h-1.5 w-1.5 shrink-0 rotate-45 bg-stone-800" />
                    <span className="uppercase">{item}.</span>
                  </li>
                ))}
              </ul>
            </div>

            <div>
              <p className="text-xs font-extrabold text-stone-800">
                <span className="text-[#8a231e] uppercase">ПРЕДЫСТОРИЯ: </span>
                {hero.backstory}
              </p>
              <p className="mt-1 text-xs font-extrabold text-stone-800">
                <span className="text-[#8a231e] uppercase">УЯЗВИМОСТЬ: </span>
                {hero.flaw}
              </p>
            </div>

            {/* 6 Crimson Hexagonal Stat Ribbons */}
            <div className="grid grid-cols-6 gap-2 py-2">
              {SHEET_STATS.map(({ key, label }) => {
                const mod = hero.stats[key]
                return (
                  <div key={key} className="text-center">
                    <div className="rounded-sm bg-[#8f2d28] px-1 py-0.5 text-[9px] font-extrabold tracking-tight text-stone-100 uppercase shadow-xs">
                      {label}
                    </div>
                    <div className="font-mono-num mt-1 text-2xl font-extrabold text-stone-800">
                      {mod >= 0 ? `+${mod}` : mod}
                    </div>
                  </div>
                )
              })}
            </div>

            <div>
              <h3 className="font-display text-xl font-bold tracking-wider text-[#8a231e] uppercase">
                СПОСОБНОСТИ:
              </h3>
              <ul className="mt-1.5 space-y-1.5 text-xs font-bold text-stone-800">
                {hero.abilities.map((ab) => (
                  <li key={ab.id}>
                    <span className="text-[#8a231e] uppercase">♦ {ab.name}: </span>
                    <span>
                      {ab.description} (зарядов: {ab.charges}/{ab.maxCharges})
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <p className="mt-3 text-right text-[11px] font-bold text-stone-700 uppercase">
            Игрок за столом: {hero.realName} • Золотых монет: {hero.goldCoins}
          </p>
        </div>
      </motion.div>
    </motion.div>
  )
}
