import api from '../utils/api.js'

// One page can submit three files. Keep the total number of concurrent PUTs bounded.
const waiting = []
let active = 0
async function withSlot(run) {
  if (active >= 4) await new Promise(resolve => waiting.push(resolve))
  else active++
  try {
    return await run()
  } finally {
    if (waiting.length) waiting.shift()()
    else active--
  }
}

function put(url, chunk, signal, progress) {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted()
    const xhr = new XMLHttpRequest()
    xhr.open('PUT', url)
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    const abort = () => xhr.abort()
    signal.addEventListener('abort', abort, { once: true })
    // A slow but moving connection should not time out on total elapsed time.
    let timer
    const reset = () => {
      clearTimeout(timer)
      timer = setTimeout(abort, 60000)
    }
    xhr.upload.onprogress = e => {
      reset()
      progress(e.loaded)
    }
    xhr.onloadend = () => {
      clearTimeout(timer)
      signal.removeEventListener('abort', abort)
      if (xhr.status >= 200 && xhr.status < 300) resolve()
      else reject(Object.assign(new Error('分片上传失败，请检查网络后继续上传'), { status: xhr.status }))
    }
    reset()
    xhr.send(chunk)
  })
}

function speedLabel(bytes, remaining) {
  if (bytes <= 0) return '等待网络响应…'
  const speed = bytes >= 1048576 ? (bytes / 1048576).toFixed(1) + ' MiB/s' : Math.ceil(bytes / 1024) + ' KiB/s'
  const sec = Math.ceil(remaining / bytes)
  return speed + (sec > 0 ? ' · 预计还需 ' + (sec >= 60 ? Math.ceil(sec / 60) + ' 分钟' : sec + ' 秒') : '')
}

export async function multipart(file, taskId, init, state, signal) {
  const base = '/tasks/upload/' + taskId + '/oss/'
  const request = async (action, params) => {
    const data = await api.post(base + action, null, { params, signal, timeout: 60000 })
    if (data.local_fallback) throw Object.assign(Error('切换本地上传'), { fallback: true })
    return data
  }
  const info = init || await request('resume')
  const partSize = info.part_size
  const count = Math.ceil(file.size / partSize)
  const done = new Set()
  const chunk = n => file.slice((n - 1) * partSize, n * partSize)
  let confirmed = 0
  const inFlight = new Map()
  let sent = 0
  let previous = 0
  let then = performance.now()
  const refresh = () => {
    state.uploadedBytes = confirmed + Array.from(inFlight.values()).reduce((a,b) => a+b, 0)
    state.progress = Math.min(99, Math.floor(100 * state.uploadedBytes / file.size))
  }
  if (info.parts && Object.keys(info.parts).length) {
    state.detail = '正在核对本地文件与已上传分片…'
    // OSS UploadPart ETags are per-part MD5 values, unlike the final multipart ETag.
    const { default: md5 } = await import('spark-md5')
    for (const [key, etag] of Object.entries(info.parts)) {
      signal.throwIfAborted()
      const number = Number(key)
      const part = chunk(number)
      if (md5.ArrayBuffer.hash(await part.arrayBuffer()) !== etag) {
        throw Error('文件内容与已上传分片不一致，请重新选择原文件')
      }
      done.add(number)
      confirmed += part.size
      refresh()
    }
  }

  let concurrency = /(^|-)2g$/.test(navigator.connection?.effectiveType || '') ? 1 : 3
  let successes = 0
  let urls = []
  const upload = async (n, first) => {
    const part = chunk(n)
    for (let attempt = 0; ; attempt++) {
      signal.throwIfAborted()
      try {
        await withSlot(() => put(urls[n-first], part, signal, loaded => {
          sent += Math.max(0, loaded - (inFlight.get(n) || 0))
          inFlight.set(n, loaded)
          refresh()
        }))
        inFlight.delete(n)
        confirmed += part.size
        refresh()
        if (++successes >= 3 && concurrency < 4) {
          concurrency++
          successes = 0
        }
        return
      } catch (e) {
        inFlight.delete(n)
        refresh()
        signal.throwIfAborted()
        if (attempt >= info.chunk_max_retries || e.fallback) throw e
        successes = 0
        concurrency = Math.max(1, concurrency - 1)
        state.detail = '正在重试第 ' + n + ' 片…'
        await new Promise(resolve => setTimeout(resolve, Math.min(4000, 500 * 2 ** attempt)))
        if (e.status === 403) {
          const fresh = await request('urls', { first: n })
          urls[n-first] = fresh.urls[0]
        }
      }
    }
  }

  state.detail = '正在连接 OSS…'
  const timer = setInterval(() => {
    const now = performance.now()
    state.detail = speedLabel((sent - previous) * 1000 / (now - then), file.size - state.uploadedBytes)
    previous = sent
    then = now
  }, 1500)
  try {
    for (let first = 1; !info.assembled && first <= count; first += 16) {
      const todo = []
      for (let n = first; n <= Math.min(first+15, count); n++) if (!done.has(n)) todo.push(n)
      if (!todo.length) continue
      urls = (await request('urls', { first })).urls
      const running = new Set()
      let failure
      while ((todo.length && !failure) || running.size) {
        while (!failure && todo.length && running.size < concurrency) {
          const job = upload(todo.shift(), first)
            .catch(error => { if (!failure || error.fallback) failure = error })
            .finally(() => running.delete(job))
          running.add(job)
        }
        await Promise.race(running)
      }
      if (failure) throw failure
    }
  } finally {
    clearInterval(timer)
  }
  signal.throwIfAborted()
  state.phase = 'confirming'
  state.detail = '正在合并并校验文件…'
  state.uploadedBytes = file.size
  await request('complete')
}
