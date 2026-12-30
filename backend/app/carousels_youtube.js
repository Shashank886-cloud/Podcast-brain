// What Podcast Brain does inside a YouTube page it has open in its own Chrome window (carousels_youtube.py): read the title, read the
// transcript YouTube shows everyone under "Show transcript", and take stills of the picture that is playing. Nothing is downloaded.
(() => {
  const wait = (ms) => new Promise((r) => setTimeout(r, ms))
  const until = async (test, ms) => { const end = Date.now() + ms; for (;;) { const got = test(); if (got || Date.now() > end) return got; await wait(250) } }
  const video = () => document.querySelector('#movie_player video') || document.querySelector('video')
  const seconds = (s) => String(s).trim().split(':').reduce((a, x) => 60 * a + Number(x), 0)
  const ROWS = 'transcript-segment-view-model, ytd-transcript-segment-renderer'
  /** A line of the transcript: "0:24", then "24 seconds" for screen readers, then what is said. */
  const read = (row) => {
    const lines = (row.innerText || row.textContent || '').split('\n').map((x) => x.trim()).filter(Boolean)
    const at = (lines.shift() || '').match(/^\d+(?::\d\d){1,2}/)
    if (lines.length > 1 && /^\d/.test(lines[0]) && lines[0].length < 45) lines.shift()
    return at && lines.length ? { start: seconds(at[0]), text: lines.join(' ').replace(/\s+/g, ' ') } : null
  }

  /** Always 1080p: going from one quality to another and back costs 17 s each time. */
  const want = () => { try { document.getElementById('movie_player').setPlaybackQualityRange('hd1080', 'hd1080') } catch { /* the page decides */ } }
  const ad = () => !!document.querySelector('.ad-showing')
  const play = (v) => { v.muted = true; if (v.paused) Promise.resolve(v.play()).catch(() => {}) }
  let begun = false
  /** Let the video itself play for a second. A jump or a pause before that, or during an ad, locks YouTube's player. An ad plays to its end. */
  const start = async () => {
    const v = video(), length = Number(((window.ytInitialPlayerResponse || {}).videoDetails || {}).lengthSeconds) || 0
    const runs = () => {
      let state = 1
      try { state = document.getElementById('movie_player').getPlayerState() } catch { /* unknown */ }
      return !ad() && state === 1 && !v.paused && v.readyState >= 3 && v.duration > 0 && (!length || Math.abs(v.duration - length) < 5)
    }
    begun = false
    want()
    const last = Date.now() + 120000
    let end = Date.now() + 30000, good = 0
    while (v && Date.now() < Math.min(end, last)) {
      if (ad()) end = Date.now() + 30000
      play(v)
      good = runs() ? good + 1 : 0
      if (good >= 5) { begun = true; v.pause(); return true }
      await wait(200)
    }
    return false
  }
  /** Go to this second and stand still there. If an ad comes up, it is played to its end first. False: the player is stuck. */
  const go = async (v, t, off) => {
    const there = () => !ad() && v.readyState >= 2 && !v.seeking && v.videoHeight && Math.abs(v.currentTime - t) < off
    for (let stuck = 0, ads = 0; stuck < 2 && ads < 4;) {
      if ((ad() || !begun) && !await start()) return false
      v.pause()
      v.currentTime = t
      await wait(150)
      if (await until(() => ad() || there(), 8000) && there()) return true
      if (ad()) { ads++; continue }
      stuck++
      play(v)                                                              // playing it for a moment can wake it
      await until(() => ad() || v.readyState >= 3, 4000)
    }
    return false
  }
  const shot = (v, tall, quality) => {
    const k = Math.min(1, tall / v.videoHeight), c = document.createElement('canvas')
    c.width = Math.round(v.videoWidth * k)
    c.height = Math.round(v.videoHeight * k)
    c.getContext('2d').drawImage(v, 0, 0, c.width, c.height)
    return c.toDataURL('image/jpeg', quality)
  }

  const pb = {
    /** Small pictures of a few seconds as they play, about ten a second: [[second, JPEG data URL]...]. One jump instead of one for each picture. */
    async burst(from, length, tall) {
      const v = video()
      if (!v) return []
      want()
      for (let i = 0; i < 3; i++) {
        if (!await go(v, from, 0.5)) return []
        const out = [], end = Date.now() + length * 1000 + 15000
        play(v)
        while (!ad() && v.currentTime < from + length && Date.now() < end && out.length < 60) {
          const at = v.currentTime
          if (v.readyState >= 2 && !v.seeking && (!out.length || at - out[out.length - 1][0] >= 0.09)) out.push([at, shot(v, tall, 0.85)])
          await wait(30)
        }
        if (!ad()) { v.pause(); return out }
      }
      return []
    },
    start,
    /** Is there something in the way that only a person can deal with? */
    asks() {
      const page = document.body ? document.body.innerText : ''
      if (/consent\.youtube|accounts\.google/.test(location.host)) return 'consent'
      if (/not a bot|confirm your age|sign in to confirm/i.test(page.slice(0, 20000))) return 'sign-in'
      const r = (window.ytInitialPlayerResponse || {}).playabilityStatus || {}
      if (r.status && !['OK', 'LOGIN_REQUIRED'].includes(r.status)) return 'gone'
      return ''
    },
    async info() {
      const v = await until(() => { const x = video(); return x && x.duration > 0 && x.videoWidth ? x : null }, 25000)
      const d = (window.ytInitialPlayerResponse || {}).videoDetails || {}
      if (v) { v.muted = true }
      return { ok: !!v, asks: pb.asks(), id: new URLSearchParams(location.search).get('v') || '', title: d.title || document.title.replace(/ - YouTube$/, ''),
        channel: d.author || '', seconds: Number(d.lengthSeconds) || (v ? v.duration : 0), live: !!d.isLiveContent && !Number(d.lengthSeconds) }
    },
    async transcript() {
      const rows = () => [...document.querySelectorAll(ROWS)]
      if (!rows().length) {
        const more = await until(() => document.querySelector('#description-inline-expander #expand, tp-yt-paper-button#expand'), 10000)
        if (more) { more.click(); await wait(700) }
        const show = await until(() => document.querySelector('ytd-video-description-transcript-section-renderer button'), 8000)
        if (!show) return []
        show.click()
        await until(() => rows().length > 0, 20000)
      }
      let n = -1
      for (let i = 0; i < 20 && n !== rows().length; i++) { n = rows().length; await wait(500) }
      return rows().map(read).filter(Boolean)
    },
    /** One still at this second, as a JPEG data URL no taller than tall. Empty when the video didn't load there: drawn anyway, it would be black.
     *  A full-size one (tall >= 1000) waits this long for 1080p. If YouTube doesn't give it, "low:480," or "none:480," (this video has no 1080p) comes first. */
    async still(t, tall, patience = 25000, quality = 0.92) {
      const v = video(), player = document.getElementById('movie_player')
      if (!v) return ''
      want()
      if (!await go(v, t, 1.5)) return ''
      const sharp = () => Math.max(v.videoWidth, v.videoHeight) >= 1900
      let note = ''
      if (tall >= 1000 && !sharp()) {                                      // YouTube fetches the sharp picture only while it plays
        play(v)
        await until(() => ad() || sharp(), patience)
        if (!await go(v, t, 1.5)) return ''
        if (!sharp()) await until(sharp, 4000)
        if (!sharp()) {
          let has = []
          try { has = player.getAvailableQualityLevels() } catch { /* unknown */ }
          note = `${has.length && !has.some((x) => /^(hd1080|hd1440|hd2160|hd2880|highres)$/.test(x)) ? 'none' : 'low'}:${v.videoHeight},`
        }
      }
      await wait(200)
      if (ad() && !await go(v, t, 1.5)) return ''
      return note + shot(v, tall, note ? 0.97 : quality)
    },
  }
  window.__pb = pb
  return 'ready'
})()
