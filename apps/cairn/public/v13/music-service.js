/**
 * Local-only music runtime. The audio element lives outside the routed page so
 * playback can continue while the user moves from Today to another view.
 */
class LocalMusicService {
  constructor() {
    this.started = false;
    this.status = 'idle';
    this.tracks = [];
    this.index = 0;
    this.error = '';
    this.audio = null;
    this.listeners = new Set();
  }

  emit() {
    const snapshot = this.snapshot();
    for (const listener of this.listeners) {
      try { listener(snapshot); } catch { /* UI listener must not break playback */ }
    }
  }

  subscribe(listener) {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  }

  ensureAudio() {
    if (this.audio || typeof document === 'undefined') return;
    const audio = document.createElement('audio');
    audio.id = 'unified-local-music-player';
    audio.hidden = true;
    audio.dataset.source = 'local-only';
    audio.addEventListener('ended', () => this.next());
    audio.addEventListener('error', () => {
      this.status = 'error';
      this.error = 'The selected local stream could not be played.';
      this.emit();
    });
    document.body.append(audio);
    this.audio = audio;
  }

  async start() {
    if (this.started) return this.snapshot();
    this.started = true;
    this.ensureAudio();
    return this.refresh();
  }

  async refresh() {
    this.status = 'loading';
    this.error = '';
    this.emit();
    try {
      const response = await fetch('/api/music', { cache: 'no-store', headers: { Accept: 'application/json' } });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      this.tracks = Array.isArray(data.tracks) ? data.tracks : Array.isArray(data.music?.tracks) ? data.music.tracks : [];
      if (this.index >= this.tracks.length) this.index = 0;
      this.status = 'ready';
    } catch (error) {
      this.tracks = [];
      this.status = 'unavailable';
      this.error = String(error?.message || error);
    }
    this.emit();
    return this.snapshot();
  }

  async scan() {
    this.status = 'scanning';
    this.error = '';
    this.emit();
    try {
      const response = await fetch('/api/music/scan', {
        method: 'POST',
        headers: { Accept: 'application/json', 'Content-Type': 'application/json' },
        body: '{}',
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
      return this.refresh();
    } catch (error) {
      this.status = 'unavailable';
      this.error = String(error?.message || error);
      this.emit();
      return this.snapshot();
    }
  }

  trackUrl(track) {
    return track?.stream_url || track?.url || `/api/music/stream?f=${encodeURIComponent(track?.name || track?.file || '')}`;
  }

  loadCurrent({ play = false } = {}) {
    this.ensureAudio();
    const track = this.tracks[this.index];
    if (!this.audio || !track) return;
    const url = this.trackUrl(track);
    if (this.audio.dataset.track !== url) {
      this.audio.src = url;
      this.audio.dataset.track = url;
      this.audio.load();
    }
    if (play) {
      this.audio.play().then(() => {
        this.status = 'playing';
        this.error = '';
        this.emit();
      }).catch((error) => {
        this.status = 'ready';
        this.error = `Browser blocked playback: ${String(error?.message || error)}`;
        this.emit();
      });
    }
  }

  play() {
    if (!this.tracks.length) return;
    this.loadCurrent({ play: true });
  }

  pause() {
    if (!this.audio) return;
    this.audio.pause();
    this.status = 'paused';
    this.emit();
  }

  next() {
    if (!this.tracks.length) return;
    this.index = (this.index + 1) % this.tracks.length;
    const wasPlaying = this.status === 'playing';
    this.loadCurrent({ play: wasPlaying });
    this.emit();
  }

  previous() {
    if (!this.tracks.length) return;
    this.index = (this.index - 1 + this.tracks.length) % this.tracks.length;
    const wasPlaying = this.status === 'playing';
    this.loadCurrent({ play: wasPlaying });
    this.emit();
  }

  snapshot() {
    const track = this.tracks[this.index] || null;
    return {
      status: this.status,
      error: this.error,
      tracks: this.tracks,
      index: this.index,
      track,
      localOnly: true,
      audioConnected: Boolean(this.audio),
    };
  }
}

export const localMusic = new LocalMusicService();
