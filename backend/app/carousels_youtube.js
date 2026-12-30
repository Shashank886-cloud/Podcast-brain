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

  /** Pictures that are only looked at come in 480p: less to load on a slow connection. The ones that are kept in 1080p. */
  const want = (tall) => { const q = tall >= 1000 ? 'hd1080' : 'large'; try { document.getElementById('movie_player').setPlaybackQualityRange(q, q) } catch { /* the page decides */ } }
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
      await until(() => !document.querySelector('.ad-showing'), 120000)
      want(1080)
      v.muted = true
      v.pause()
      const there = () => v.readyState >= 2 && !v.seeking && Math.abs(v.currentTime - from) < 0.5
      for (let i = 0; i < 3 && !there(); i++) { v.currentTime = from; await wait(150); await until(there, 5000) }
      if (!there()) return []
      const out = [], end = Date.now() + length * 1000 + 15000
      Promise.resolve(v.play()).catch(() => {})
      while (v.currentTime < from + length && Date.now() < end && out.length < 60) {
        const at = v.currentTime
        if (v.readyState >= 2 && !v.seeking && (!out.length || at - out[out.length - 1][0] >= 0.09)) out.push([at, shot(v, tall, 0.85)])
        await wait(30)
      }
      v.pause()
      return out
    },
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
      await until(() => !document.querySelector('.ad-showing'), 120000)
      want(tall)
      v.muted = true
      v.pause()
      const there = new Promise((r) => { v.addEventListener('seeked', r, { once: true }); setTimeout(r, 8000) })
      v.currentTime = t
      await there
      const loaded = () => v.readyState >= 2 && !v.seeking && v.videoHeight && Math.abs(v.currentTime - t) < 1.5
      const back = async () => { v.pause(); v.currentTime = t; await wait(100); return until(loaded, 8000) }
      const play = () => { v.muted = true; Promise.resolve(v.play()).catch(() => {}) }
      if (!await until(loaded, 8000)) {                                    // stuck: playing it for a moment can wake it
        play()
        await until(loaded, 8000)
        if (!await back()) return ''
      }
      const sharp = () => Math.max(v.videoWidth, v.videoHeight) >= 1900
      let note = ''
      if (tall >= 1000 && !sharp()) {                                      // YouTube fetches the sharp picture only while it plays
        play()
        await until(sharp, patience)
        if (!await back()) return ''
        if (!sharp()) await until(sharp, 4000)
        if (!sharp()) {
          let has = []
          try { has = player.getAvailableQualityLevels() } catch { /* unknown */ }
          note = `${has.length && !has.some((x) => /^(hd1080|hd1440|hd2160|hd2880|highres)$/.test(x)) ? 'none' : 'low'}:${v.videoHeight},`
        }
      }
      await wait(200)
      return note + shot(v, tall, note ? 0.97 : quality)
    },
  }
  window.__pb = pb
  return 'ready'
})()
