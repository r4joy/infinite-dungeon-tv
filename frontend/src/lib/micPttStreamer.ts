/**
 * Mobile Microphone PTT Streamer (/play ONLY).
 * Zero audio output — captures mono mic audio ONLY while PTT is pressed and
 * downsamples to 16000 Hz 16-bit signed PCM frames for Gemini 4 Live API.
 */
export class MicPttStreamer {
  private stream: MediaStream | null = null
  private audioCtx: AudioContext | null = null
  private sourceNode: MediaStreamAudioSourceNode | null = null
  private processorNode: ScriptProcessorNode | null = null
  private silentSink: GainNode | null = null
  private active = false
  private onChunk: ((pcm16k: ArrayBuffer) => void) | null = null

  async start(onChunk: (pcm16k: ArrayBuffer) => void): Promise<{ ok: boolean; error?: string }> {
    this.onChunk = onChunk
    this.active = true

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return {
        ok: false,
        error: 'Браузер заблокировал микрофон (нужен HTTPS или localhost). Эфир все равно открыт.',
      }
    }

    try {
      if (!this.stream) {
        this.stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            channelCount: 1,
          },
          video: false,
        })
      }
      this.stream.getAudioTracks().forEach((t) => {
        t.enabled = true
      })

      if (!this.audioCtx) {
        const AudioCtx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
        this.audioCtx = new AudioCtx()
      }
      if (this.audioCtx.state === 'suspended') {
        await this.audioCtx.resume()
      }

      if (!this.sourceNode) {
        this.sourceNode = this.audioCtx.createMediaStreamSource(this.stream)
        this.processorNode = this.audioCtx.createScriptProcessor(2048, 1, 1)
        // Zero-gain sink ensures ZERO sound ever plays through the phone speaker!
        this.silentSink = this.audioCtx.createGain()
        this.silentSink.gain.value = 0

        const inputRate = this.audioCtx.sampleRate
        this.processorNode.onaudioprocess = (event) => {
          if (!this.active || !this.onChunk) return
          const floatSamples = event.inputBuffer.getChannelData(0)
          const pcm16 = downsampleTo16kPcm(floatSamples, inputRate)
          if (pcm16.byteLength > 0) {
            this.onChunk(pcm16)
          }
        }

        this.sourceNode.connect(this.processorNode)
        this.processorNode.connect(this.silentSink)
        this.silentSink.connect(this.audioCtx.destination)
      }

      return { ok: true }
    } catch (err) {
      return {
        ok: false,
        error: err instanceof Error ? err.message : 'Нет доступа к микрофону',
      }
    }
  }

  stop(): void {
    this.active = false
    this.onChunk = null
    if (this.stream) {
      this.stream.getAudioTracks().forEach((t) => {
        t.enabled = false
      })
    }
  }

  dispose(): void {
    this.stop()
    if (this.processorNode) {
      this.processorNode.disconnect()
      this.processorNode = null
    }
    if (this.sourceNode) {
      this.sourceNode.disconnect()
      this.sourceNode = null
    }
    if (this.stream) {
      this.stream.getTracks().forEach((t) => t.stop())
      this.stream = null
    }
    if (this.audioCtx) {
      void this.audioCtx.close()
      this.audioCtx = null
    }
  }
}

function downsampleTo16kPcm(input: Float32Array, inputSampleRate: number): ArrayBuffer {
  const targetRate = 16000
  if (inputSampleRate === targetRate) {
    const buf = new ArrayBuffer(input.length * 2)
    const view = new DataView(buf)
    for (let i = 0; i < input.length; i++) {
      const s = Math.max(-1, Math.min(1, input[i]))
      view.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true)
    }
    return buf
  }

  const ratio = inputSampleRate / targetRate
  const outLength = Math.floor(input.length / ratio)
  const buf = new ArrayBuffer(outLength * 2)
  const view = new DataView(buf)
  let offsetResult = 0
  let offsetBuffer = 0

  while (offsetResult < outLength) {
    const nextOffsetBuffer = Math.round((offsetResult + 1) * ratio)
    let accum = 0
    let count = 0
    for (let i = offsetBuffer; i < nextOffsetBuffer && i < input.length; i++) {
      accum += input[i]
      count++
    }
    const sample = count > 0 ? Math.max(-1, Math.min(1, accum / count)) : 0
    view.setInt16(offsetResult * 2, sample < 0 ? sample * 0x8000 : sample * 0x7fff, true)
    offsetResult++
    offsetBuffer = nextOffsetBuffer
  }
  return buf
}
