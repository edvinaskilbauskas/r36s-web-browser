/*
 * AudioContext. Nothing is heard from it: sound.py plays files, not what scripts mix. It is here because many pages
 * make one as soon as they start, and would stop right there without it. Players that know a second way to play
 * (Howler goes on with <audio>, which is heard) have to be told that this one does not work: see avoid().
 */
export function addQuietAudio(G, { later, clock }) {
  let silent = true;
  const no = m => { const e = new Error(m); e.name = 'NotSupportedError'; return e; };
  const E = G.EventTarget;
  class AudioParam {
    constructor(v) { this.value = this.defaultValue = v; this.minValue = -3.4e38; this.maxValue = 3.4e38; this.automationRate = 'a-rate'; }
    setValueAtTime(v) { this.value = v; return this; }
    linearRampToValueAtTime(v) { this.value = v; return this; }
    exponentialRampToValueAtTime(v) { this.value = v; return this; }
    setTargetAtTime(v) { this.value = v; return this; }
    setValueCurveAtTime(v) { if (v.length) this.value = v[v.length - 1]; return this; }
    cancelScheduledValues() { return this; }
    cancelAndHoldAtTime() { return this; }
  }
  class AudioNode extends E {
    constructor(context, more) { super(); this.context = context; this.numberOfInputs = this.numberOfOutputs = 1; this.channelCount = 2; this.channelCountMode = 'max'; this.channelInterpretation = 'speakers'; Object.assign(this, more); }
    connect(to) { return to instanceof AudioNode ? to : undefined; }
    disconnect() {}
  }
  class AudioBuffer {
    constructor(o) { this.numberOfChannels = o.numberOfChannels || 1; this.length = o.length; this.sampleRate = o.sampleRate; this.duration = o.length / o.sampleRate; this._parts = []; }
    getChannelData(n) { if (!(n >= 0 && n < this.numberOfChannels)) throw new G.DOMException('no such channel', 'IndexSizeError'); return this._parts[n] ??= new Float32Array(this.length); }
    copyToChannel(from, n, start = 0) { const to = this.getChannelData(n); to.set(from.subarray(0, Math.max(0, to.length - start)), start); }
    copyFromChannel(to, n, start = 0) { to.set(this.getChannelData(n).subarray(start, start + to.length)); }
  }
  /** What starts and stops: it ends when it would have. */
  class Source extends AudioNode {
    start(when = 0, offset = 0, duration) {
      const b = this.buffer, all = duration ?? (b && !this.loop ? Math.max(0, b.duration - offset) / (this.playbackRate.value || 1) : Infinity);
      if (all < 1e6) this._end(Math.max(0, when - this.context.currentTime) + all);
    }
    stop(when = 0) { this._end(Math.max(0, when - this.context.currentTime)); }
    _end(seconds) { const turn = this._turn = {}; later(() => { if (this._turn === turn) this.dispatchEvent(new G.Event('ended')); }, seconds * 1000); }
    get onended() { return this._on || null; }
    set onended(f) { if (this._on) this.removeEventListener('ended', this._on); this._on = typeof f === 'function' ? f : null; if (this._on) this.addEventListener('ended', this._on); }
  }
  const P = v => new AudioParam(v);
  class AudioContext extends E {
    constructor(o) {
      if (!silent) throw no('AudioContext is not available');
      super(); this.sampleRate = o && o.sampleRate || 44100; this.state = 'suspended'; this.baseLatency = 0.01; this.outputLatency = 0; this.onstatechange = null;
      this._at = 0; this._since = 0;
      this.destination = new AudioNode(this, { maxChannelCount: 2, numberOfOutputs: 0 });
      const spot = () => ({ positionX: P(0), positionY: P(0), positionZ: P(0), setPosition() {}, setOrientation() {} });
      this.listener = { ...spot(), forwardX: P(0), forwardY: P(0), forwardZ: P(-1), upX: P(0), upY: P(1), upZ: P(0) };
      this.audioWorklet = { addModule: () => Promise.reject(no('AudioWorklet is not available')) };
    }
    get currentTime() { return this.state === 'running' ? this._at + (clock() - this._since) / 1000 : this._at; }
    _go(state) {
      if (this.state === 'closed') return Promise.reject(new G.DOMException('it is closed', 'InvalidStateError'));
      if (this.state !== state) {
        this._at = this.currentTime; this._since = clock(); this.state = state;
        later(() => { const e = new G.Event('statechange'); this.dispatchEvent(e); if (typeof this.onstatechange === 'function') this.onstatechange(e); }, 0);
      }
      return Promise.resolve();
    }
    resume() { return this._go('running'); }
    suspend() { return this._go('suspended'); }
    close() { return this._go('closed'); }
    createBuffer(numberOfChannels, length, sampleRate) { return new AudioBuffer({ numberOfChannels, length, sampleRate }); }
    /** A second of silence, so that what waits for its sounds goes on. */
    decodeAudioData(data, done) { const b = this.createBuffer(2, this.sampleRate, this.sampleRate); if (typeof done === 'function') later(() => done(b), 0); return Promise.resolve(b); }
    createBufferSource() { return new Source(this, { buffer: null, loop: false, loopStart: 0, loopEnd: 0, playbackRate: P(1), detune: P(0) }); }
    createOscillator() { return new Source(this, { type: 'sine', frequency: P(440), detune: P(0), setPeriodicWave() {} }); }
    createConstantSource() { return new Source(this, { offset: P(1) }); }
    createGain() { return new AudioNode(this, { gain: P(1) }); }
    createDelay() { return new AudioNode(this, { delayTime: P(0) }); }
    createStereoPanner() { return new AudioNode(this, { pan: P(0) }); }
    createPanner() { return new AudioNode(this, { ...spot0(), panningModel: 'equalpower', distanceModel: 'inverse', refDistance: 1, maxDistance: 10000, rolloffFactor: 1, coneInnerAngle: 360, coneOuterAngle: 360, coneOuterGain: 0 }); }
    createBiquadFilter() { return new AudioNode(this, { type: 'lowpass', frequency: P(350), Q: P(1), gain: P(0), detune: P(0), getFrequencyResponse() {} }); }
    createDynamicsCompressor() { return new AudioNode(this, { threshold: P(-24), knee: P(30), ratio: P(12), attack: P(0.003), release: P(0.25), reduction: 0 }); }
    createConvolver() { return new AudioNode(this, { buffer: null, normalize: true }); }
    createWaveShaper() { return new AudioNode(this, { curve: null, oversample: 'none' }); }
    createChannelSplitter() { return new AudioNode(this); }
    createChannelMerger() { return new AudioNode(this); }
    createScriptProcessor(bufferSize = 4096) { return new AudioNode(this, { bufferSize, onaudioprocess: null }); }
    createMediaElementSource(mediaElement) { return new AudioNode(this, { mediaElement }); }
    createMediaStreamSource(mediaStream) { return new AudioNode(this, { mediaStream }); }
    createMediaStreamDestination() { return new AudioNode(this, { stream: null }); }
    createPeriodicWave() { return {}; }
    createAnalyser() {
      return new AudioNode(this, { fftSize: 2048, get frequencyBinCount() { return this.fftSize / 2; }, minDecibels: -100, maxDecibels: -30, smoothingTimeConstant: 0.8,
        getByteFrequencyData(a) { a.fill(0); }, getByteTimeDomainData(a) { a.fill(128); }, getFloatFrequencyData(a) { a.fill(-Infinity); }, getFloatTimeDomainData(a) { a.fill(0); } });
    }
  }
  const spot0 = () => ({ positionX: P(0), positionY: P(0), positionZ: P(0), orientationX: P(1), orientationY: P(0), orientationZ: P(0), setPosition() {}, setOrientation() {} });
  for (const [n, C] of Object.entries({ AudioContext, webkitAudioContext: AudioContext, AudioNode, AudioParam, AudioBuffer }))
    if (!(n in G)) Object.defineProperty(G, n, { configurable: true, writable: true, value: C });
  return { avoid() { silent = false; } };
}
