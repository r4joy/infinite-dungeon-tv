import type { MoodType } from '../types/game'

const MOOD_CHORDS: Record<MoodType, number[]> = {
  tavern: [146.83, 220.0, 293.66, 369.99], // D major warm lute drone
  suspense: [110.0, 164.81, 207.65, 246.94], // A minor mysterious
  battle: [130.81, 196.0, 261.63, 311.13], // C minor driving fifths
  comedy: [174.61, 220.0, 261.63, 349.23], // F major bouncy
  boss: [98.0, 146.83, 185.0, 207.65], // G dark diminished
  sad: [123.47, 185.0, 220.0, 293.66], // B minor melancholic
  finale: [146.83, 220.0, 277.18, 329.63], // Dmaj7 triumphant
}

class TableAudioEngine {
  private ctx: AudioContext | null = null
  private voiceGain: GainNode | null = null
  private musicGain: GainNode | null = null
  private analyser: AnalyserNode | null = null
  private scheduledVoiceNodes: Set<AudioBufferSourceNode> = new Set()
  private ambientOscs: OscillatorNode[] = []
  private nextVoiceTime = 0
  private voiceVolume = 1.0
  private musicVolume = 0.45
  private duckRatio = 1.0
  private currentMood: MoodType = 'tavern'
  private unlocked = false

  isUnlocked(): boolean {
    return this.unlocked && this.ctx?.state === 'running'
  }

  async unlock(): Promise<boolean> {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
      this.ctx = new AudioCtx({ sampleRate: 24000 })

      this.voiceGain = this.ctx.createGain()
      this.voiceGain.gain.value = this.voiceVolume

      this.analyser = this.ctx.createAnalyser()
      this.analyser.fftSize = 64
      this.voiceGain.connect(this.analyser)
      this.analyser.connect(this.ctx.destination)

      this.musicGain = this.ctx.createGain()
      this.musicGain.gain.value = this.musicVolume * 0.14
      this.musicGain.connect(this.ctx.destination)
    }

    if (this.ctx.state === 'suspended') {
      await this.ctx.resume()
    }
    this.unlocked = this.ctx.state === 'running'
    if (this.unlocked && this.ambientOscs.length === 0) {
      this.startAmbientLoop(this.currentMood)
    }
    return this.unlocked
  }

  setVolumes(voiceVolume: number, musicVolume: number): void {
    this.voiceVolume = voiceVolume
    this.musicVolume = musicVolume
    if (this.ctx && this.voiceGain) {
      this.voiceGain.gain.setTargetAtTime(voiceVolume, this.ctx.currentTime, 0.04)
    }
    this.applyMusicGain()
  }

  private applyMusicGain(): void {
    if (this.ctx && this.musicGain) {
      const target = this.musicVolume * 0.14 * this.duckRatio
      this.musicGain.gain.setTargetAtTime(target, this.ctx.currentTime, 0.08)
    }
  }

  setMood(mood: MoodType): void {
    if (mood === this.currentMood && this.ambientOscs.length > 0) return
    this.currentMood = mood
    if (this.unlocked) {
      this.startAmbientLoop(mood)
    }
  }

  private startAmbientLoop(mood: MoodType): void {
    if (!this.ctx || !this.musicGain) return
    const now = this.ctx.currentTime
    for (const osc of this.ambientOscs) {
      try {
        osc.stop(now + 0.25)
      } catch {
        // ignore already stopped
      }
    }
    this.ambientOscs = []

    const freqs = MOOD_CHORDS[mood] || MOOD_CHORDS.tavern
    freqs.forEach((freq, idx) => {
      if (!this.ctx || !this.musicGain) return
      const osc = this.ctx.createOscillator()
      const filter = this.ctx.createBiquadFilter()
      const subGain = this.ctx.createGain()

      osc.type = idx % 2 === 0 ? 'triangle' : 'sine'
      osc.frequency.setValueAtTime(freq, now)
      filter.type = 'lowpass'
      filter.frequency.setValueAtTime(520, now)

      subGain.gain.setValueAtTime(0.001, now)
      subGain.gain.linearRampToValueAtTime(0.22 / freqs.length, now + 0.6)

      osc.connect(filter)
      filter.connect(subGain)
      subGain.connect(this.musicGain)
      osc.start(now)
      this.ambientOscs.push(osc)
    })
  }

  enqueuePcmBase64(
    pcmBase64: string,
    sampleRate = 24000,
    demoTtsText?: string,
    demoVoiceSegments?: Array<{ register: string; text: string }>
  ): void {
    if ((demoVoiceSegments?.length || demoTtsText) && 'speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel()
        const voices = window.speechSynthesis.getVoices()
        const ruVoice =
          voices.find((v) => v.lang.startsWith('ru') && /male|dmitry|pavel|yuri|maxim/i.test(v.name)) ||
          voices.find((v) => v.lang.startsWith('ru')) ||
          null

        const registerProfiles: Record<string, { rate: number; pitch: number }> = {
          narrator: { rate: 0.96, pitch: 0.84 },   // Бархатный баритон Летописца
          deadpan: { rate: 0.91, pitch: 0.78 },    // Вежливый покерфейс Бреганова
          assistant: { rate: 0.94, pitch: 0.88 },  // «Уважаемая ассистесса...»
          elf: { rate: 1.04, pitch: 1.18 },        // Высокомерный тенор Эльфанаэла
          gnome: { rate: 1.26, pitch: 1.46 },      // Визгливый гном / гоблин
          boss: { rate: 0.78, pitch: 0.52 },       // Суббасовый дракон / Маска
        }

        const segs =
          demoVoiceSegments && demoVoiceSegments.length > 0
            ? demoVoiceSegments
            : [{ register: 'narrator', text: demoTtsText || '' }]

        for (const seg of segs) {
          if (!seg.text.trim()) continue
          const prof = registerProfiles[seg.register] || registerProfiles.narrator
          const utter = new SpeechSynthesisUtterance(seg.text)
          utter.lang = 'ru-RU'
          if (ruVoice) utter.voice = ruVoice
          utter.rate = prof.rate
          utter.pitch = prof.pitch
          utter.volume = Math.min(1, this.voiceVolume)
          window.speechSynthesis.speak(utter)
        }
      } catch {
        // fallback purely to PCM audio buffer
      }
    }

    if (!this.ctx || !this.voiceGain || this.ctx.state !== 'running') return

    const binary = window.atob(pcmBase64)
    const byteLen = binary.length
    const sampleCount = Math.floor(byteLen / 2)
    if (sampleCount <= 0) return

    const bytes = new Uint8Array(byteLen)
    for (let i = 0; i < byteLen; i++) {
      bytes[i] = binary.charCodeAt(i)
    }
    const view = new DataView(bytes.buffer)
    const audioBuffer = this.ctx.createBuffer(1, sampleCount, sampleRate)
    const channel = audioBuffer.getChannelData(0)
    // Lower PCM synth gain slightly when native Russian TTS is speaking concurrently
    const scale = demoTtsText && 'speechSynthesis' in window ? 0.16 : 1.0
    for (let i = 0; i < sampleCount; i++) {
      channel[i] = (view.getInt16(i * 2, true) / 32768) * scale
    }

    const src = this.ctx.createBufferSource()
    src.buffer = audioBuffer
    src.connect(this.voiceGain)

    const now = this.ctx.currentTime
    if (this.nextVoiceTime < now + 0.02) {
      this.nextVoiceTime = now + 0.03
    }
    src.start(this.nextVoiceTime)
    this.nextVoiceTime += audioBuffer.duration

    this.scheduledVoiceNodes.add(src)
    src.onended = () => {
      this.scheduledVoiceNodes.delete(src)
    }
  }

  bargeIn(duckRatio = 0.4): void {
    this.stopShowcaseClip()
    for (const node of this.scheduledVoiceNodes) {
      try {
        node.stop()
        node.disconnect()
      } catch {
        // ignore
      }
    }
    this.scheduledVoiceNodes.clear()
    this.nextVoiceTime = 0
    if ('speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel()
      } catch {
        // ignore
      }
    }
    this.duckRatio = duckRatio
    this.applyMusicGain()
  }

  private activeShowcaseAudio: HTMLAudioElement | null = null

  async playShowcaseClip(url: string, _duckMusic = false): Promise<void> {
    this.stopShowcaseClip()
    if ('speechSynthesis' in window) {
      try {
        window.speechSynthesis.cancel()
      } catch {
        // ignore
      }
    }
    // Studio showcase MP3s already include mastered tavern lute & torch ambience + wooden tabletop foley
    this.duckRatio = 0.04
    this.applyMusicGain()

    const cacheBustUrl = url.includes('?') ? url : `${url}?v=studio2`
    const audio = new Audio(cacheBustUrl)
    audio.volume = Math.min(1, Math.max(0.05, this.voiceVolume))
    this.activeShowcaseAudio = audio

    if (this.ctx && this.voiceGain && this.ctx.state === 'running') {
      try {
        const mediaSrc = this.ctx.createMediaElementSource(audio)
        mediaSrc.connect(this.voiceGain)
      } catch {
        // fallback to native HTMLAudioElement output
      }
    }

    audio.onended = () => {
      if (this.activeShowcaseAudio === audio) {
        this.activeShowcaseAudio = null
      }
    }

    try {
      await audio.play()
    } catch {
      // autoplay blocked until first user click; unlock button handles click-started runs
    }
  }

  stopShowcaseClip(): void {
    if (this.activeShowcaseAudio) {
      try {
        this.activeShowcaseAudio.pause()
        this.activeShowcaseAudio.src = ''
      } catch {
        // ignore
      }
      this.activeShowcaseAudio = null
    }
  }

  isShowcaseClipPlaying(): boolean {
    return Boolean(this.activeShowcaseAudio && !this.activeShowcaseAudio.paused)
  }

  restoreDucking(): void {
    this.duckRatio = 1.0
    this.applyMusicGain()
  }

  getVoiceLevel(): number {
    if (!this.analyser || !this.unlocked) return 0
    const buf = new Uint8Array(this.analyser.frequencyBinCount)
    this.analyser.getByteFrequencyData(buf)
    let sum = 0
    for (let i = 0; i < buf.length; i++) sum += buf[i]
    return Math.min(1, sum / (buf.length * 145))
  }

  playCoinSfx(): void {
    if (!this.ctx || this.ctx.state !== 'running' || this.isShowcaseClipPlaying()) return
    const now = this.ctx.currentTime
    // Warm oak impact + metallic gold coin harmonic shimmer
    ;[1480.0, 2215.0, 3390.0].forEach((freq, i) => {
      if (!this.ctx) return
      const osc = this.ctx.createOscillator()
      const gain = this.ctx.createGain()
      osc.type = 'sine'
      osc.frequency.setValueAtTime(freq, now + 0.02)
      gain.gain.setValueAtTime(0.11 / (i + 1), now + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.0008, now + 0.58)
      osc.connect(gain)
      gain.connect(this.ctx.destination)
      osc.start(now + 0.02)
      osc.stop(now + 0.6)
    })
  }

  playDiceSfx(isCrit20: boolean, isCrit1: boolean): void {
    if (!this.ctx || this.ctx.state !== 'running' || this.isShowcaseClipPlaying()) return
    const now = this.ctx.currentTime
    // Wooden tabletop taps followed by warm acoustic lute/cello chord (no 8-bit sawtooth buzzers)
    ;[0.0, 0.09, 0.16, 0.21].forEach((t, idx) => {
      if (!this.ctx) return
      const thud = this.ctx.createOscillator()
      const g = this.ctx.createGain()
      thud.type = 'sine'
      thud.frequency.setValueAtTime(260 + idx * 24, now + t)
      thud.frequency.exponentialRampToValueAtTime(95, now + t + 0.04)
      g.gain.setValueAtTime(0.14 * (1 - idx * 0.18), now + t)
      g.gain.exponentialRampToValueAtTime(0.001, now + t + 0.045)
      thud.connect(g)
      g.connect(this.ctx.destination)
      thud.start(now + t)
      thud.stop(now + t + 0.05)
    })
    const chord = isCrit20
      ? [146.83, 220.0, 293.66, 369.99]
      : isCrit1
        ? [110.0, 130.81, 155.56]
        : [146.83, 220.0]

    chord.forEach((freq) => {
      if (!this.ctx) return
      const osc = this.ctx.createOscillator()
      const filter = this.ctx.createBiquadFilter()
      const gain = this.ctx.createGain()
      osc.type = 'triangle'
      osc.frequency.setValueAtTime(freq, now + 0.24)
      filter.type = 'lowpass'
      filter.frequency.setValueAtTime(680, now + 0.24)
      gain.gain.setValueAtTime(0.12 / chord.length, now + 0.24)
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.85)
      osc.connect(filter)
      filter.connect(gain)
      gain.connect(this.ctx.destination)
      osc.start(now + 0.24)
      osc.stop(now + 0.88)
    })
  }

  playHeroArrivalSfx(): void {
    if (!this.ctx || this.ctx.state !== 'running' || this.isShowcaseClipPlaying()) return
    const now = this.ctx.currentTime
    // Warm tavern lute arpeggio flourish when a new hero crashes into the dungeon
    ;[196.0, 246.94, 293.66, 392.0].forEach((freq, idx) => {
      if (!this.ctx) return
      const osc = this.ctx.createOscillator()
      const filter = this.ctx.createBiquadFilter()
      const gain = this.ctx.createGain()
      const t0 = now + idx * 0.075
      osc.type = 'triangle'
      osc.frequency.setValueAtTime(freq, t0)
      filter.type = 'lowpass'
      filter.frequency.setValueAtTime(820, t0)
      gain.gain.setValueAtTime(0.11, t0)
      gain.gain.exponentialRampToValueAtTime(0.001, t0 + 0.65)
      osc.connect(filter)
      filter.connect(gain)
      gain.connect(this.ctx.destination)
      osc.start(t0)
      osc.stop(t0 + 0.68)
    })
  }
}

export const tableAudio = new TableAudioEngine()
