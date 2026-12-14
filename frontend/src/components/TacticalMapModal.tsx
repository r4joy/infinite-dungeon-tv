import { X } from 'lucide-react'
import { motion } from 'framer-motion'
import type { MapGrid, PlayerCharacter } from '../types/game'

interface TacticalMapModalProps {
  sceneName: string
  mapGrid: MapGrid
  players: PlayerCharacter[]
  onClose: () => void
}

export function TacticalMapModal({ sceneName, mapGrid, players, onClose }: TacticalMapModalProps) {
  const playerMap = new Map(players.map((p) => [p.id, p]))

  return (
    <motion.div
      id="tactical-map-overlay"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 z-40 flex items-center justify-center bg-black/75 p-6 backdrop-blur-sm"
    >
      <motion.div
        initial={{ scale: 0.93, y: 16 }}
        animate={{ scale: 1, y: 0 }}
        exit={{ scale: 0.95, y: 10 }}
        className="tavern-panel relative flex w-full max-w-5xl flex-col overflow-hidden rounded-2xl"
      >
        <div className="flex items-center justify-between border-b border-amber-200/15 px-6 py-3.5">
          <div>
            <span className="text-xs font-bold tracking-widest text-amber-400 uppercase">
              Тактическая мини-карта
            </span>
            <h2 className="font-display text-xl font-bold text-amber-50">{sceneName}</h2>
          </div>
          <button
            id="btn-close-map"
            onClick={onClose}
            className="rounded-lg bg-stone-800/80 p-2 text-stone-300 transition hover:bg-stone-700 hover:text-amber-100"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="relative aspect-video w-full overflow-hidden bg-stone-950">
          {mapGrid.mapImageUrl && (
            <img
              src={mapGrid.mapImageUrl}
              alt={sceneName}
              className="h-full w-full object-cover"
            />
          )}

          {mapGrid.entities.map((ent) => {
            const hero = ent.type === 'player' ? playerMap.get(ent.id) : undefined
            const label = hero?.characterName || ent.name || ent.id
            const isEnemy = ent.type === 'enemy'
            const isAfk = hero?.status === 'afk'

            return (
              <div
                key={ent.id}
                id={`map-token-${ent.id}`}
                style={{ left: `${ent.x}%`, top: `${ent.y}%` }}
                className={`absolute -translate-x-1/2 -translate-y-1/2 transition-all duration-300 ${
                  isAfk ? 'opacity-55 grayscale' : ''
                }`}
              >
                <div className="flex flex-col items-center">
                  {hero?.tokenUrl ? (
                    <div className="relative h-20 w-20">
                      <img
                        src={hero.tokenUrl}
                        alt={label}
                        className="h-full w-full object-contain drop-shadow-[0_6px_10px_rgba(0,0,0,0.85)]"
                      />
                      {isAfk && (
                        <span className="absolute -top-1 -right-1 rounded-full bg-stone-900 px-1.5 py-0.5 text-[9px] font-extrabold text-amber-300 ring-1 ring-amber-400/50">
                          AFK
                        </span>
                      )}
                    </div>
                  ) : (
                    <div
                      className={`flex h-16 w-16 items-center justify-center overflow-hidden rounded-full border-3 shadow-2xl ${
                        isEnemy
                          ? 'border-red-600 bg-red-950 text-red-100'
                          : ent.type === 'prop'
                            ? 'border-stone-800 bg-amber-950 text-amber-100'
                            : 'border-amber-400 bg-stone-900 text-amber-100'
                      }`}
                    >
                      <span className="text-xs font-extrabold uppercase">
                        {label.slice(0, 2)}
                      </span>
                    </div>
                  )}
                  <span className="mt-0.5 rounded-md bg-stone-950/90 px-2 py-0.5 text-xs font-bold whitespace-nowrap text-amber-50 shadow">
                    {label}
                  </span>
                </div>
              </div>
            )
          })}
        </div>
      </motion.div>
    </motion.div>
  )
}
