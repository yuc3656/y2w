// 离线浏览器回归。只访问构建产物，按指定次序返回接口响应。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { readFileSync, readdirSync } from 'node:fs'
import { parse, compileScript, compileTemplate } from 'vue/compiler-sfc'
import path from 'node:path'
import { gzipSync } from 'node:zlib'
import { chromium } from 'playwright'

const dist = path.resolve('.verify/races')
let browser
before(async () => { browser = await chromium.launch() })
after(async () => { await browser?.close() })

function task(id, status = 'completed') {
  return {
    task_id: id, status, user_no: 1, smart_title: id, original_filename: id + '.mp3',
    created_at: '2026-12-14T10:00:00', duration: 60, task_type: 'upload',
    file_size: 1000, asr_model: 'doubao_v2',
  }
}

const note = { content: '# Original', version: 1, note_id: '1', can_edit: true, updated_at: '2026-12-14T10:00:00' }
const fixtures = {
  '/api/auth/captcha': { disabled: true },
  '/api/user/config': { theme: 'graphite' },
  '/api/auth/me': { username: 'demo', user_type: 'user', display_name: 'Test', user_no: 1 },
  '/api/asr/models': [],
  '/api/user/quota': { total_seconds: 500, used_seconds: 1, remaining_seconds: 499 },
  '/api/feedback/unread-count': { unread_count: 0 },
  '/api/tasks/NOTE': { ...task('NOTE'), transcript: '原文', content_availability: { raw: true, note: true } },
  '/api/tasks/NOTE/note': { notes: [note], can_create: true, max_notes: 5 },
}

// 从本地路由记录资源，使用虚拟时间的页面没有浏览器性能条目。
const pageAssets = new WeakMap()
async function openPage(t, routePath, respond) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
  pageAssets.set(page, new Set())
  page.setDefaultTimeout(6000)
  const errors = []
  page.on('pageerror', e => errors.push(e.message))
  t.after(async () => {
    await page.close()
    assert.deepEqual(errors, [])
  })
  await page.route('**/*', async route => {
    const req = route.request()
    const url = new URL(req.url())
    if (url.host !== 'app.test') return route.abort()
    if (url.pathname.startsWith('/api/')) {
      const result = await respond(url, req)
      return route.fulfill(result ?? { json: fixtures[url.pathname] ?? {} })
    }
    const file = url.pathname.startsWith('/assets/') || ['/favicon.svg', '/signature.css', '/manrope-latin.woff2', '/noto-sc-ui.woff2', '/noto-sc-text.woff2', '/river-voice.webp', '/river-moon.webp', '/river-dawn.webp', '/river-serif.woff2'].includes(url.pathname)
      ? url.pathname : 'index.html'
    if (/\.(js|css)$/.test(file)) pageAssets.get(page).add(file)
    return route.fulfill({ path: path.join(dist, file) })
  })
  if (routePath === '/' || routePath === '/task/OPT') await page.clock.install()
  await page.goto('http://app.test' + routePath, { waitUntil: 'domcontentloaded' })
  return page
}

// 统计页面实际用到的本地资源，按 URL 去重。只报告体积，不对构建散列或机器性能设阈值。
async function reportAssets(t, page, label) {
  let bytes = 0
  for (const file of pageAssets.get(page)) bytes += gzipSync(readFileSync(path.join(dist, file))).length
  assert.ok(bytes > 0)
  t.diagnostic(label + ' JS + CSS (gzip) ' + bytes + ' B')
}

// 主动放行迟到的请求，避免用固定延迟猜测响应顺序。
function gate() {
  let release
  const wait = new Promise(resolve => { release = resolve })
  return { wait, release }
}

test('账号菜单在新标签页打开 GitHub 项目，保留独立分享按钮', async t => {
  const page = await openPage(t, '/', async () => undefined)
  await page.locator('.user-trigger').click()
  const link = page.getByRole('link', { name: 'GitHub', exact: true })
  await link.waitFor()
  assert.equal(await link.getAttribute('href'), 'https://github.com/yuc3656/y2w')
  assert.equal(await link.getAttribute('target'), '_blank')
  assert.match(await link.getAttribute('rel'), /noopener/)
  await link.click({ trial: true })
  await page.getByRole('button', { name: '点我分享' }).click({ trial: true })
})

test('已登录首页仅初始化一次，晚到的配置不能覆盖用户刚选的主题', async t => {
  const counts = {}
  const config = gate()
  const page = await openPage(t, '/', async (url, req) => {
    if (req.method() === 'GET') counts[url.pathname] = (counts[url.pathname] || 0) + 1
    if (url.pathname === '/api/tasks/list') return { json: { total: 1, items: [task('DEMO')] } }
    if (url.pathname === '/api/user/config') {
      await config.wait
      return { json: { theme: 'night', oss_accelerated: 'true' } }
    }
  })
  await page.locator('.smart-title').first().waitFor()
  await page.locator('.quota-ring').waitFor()
  await reportAssets(t, page, '首页')
  await page.locator('.theme-header-btn').click()
  const saved = page.waitForResponse('**/user/config/theme')
  await page.locator('.theme-option').filter({ hasText: '护眼' }).click()
  await saved
  const returning = page.waitForResponse('**/user/config')
  config.release()
  await (await returning).finished()
  await page.clock.fastForward(100)
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'eyecare')
  for (const path of ['auth/me', 'user/config', 'feedback/unread-count', 'user/quota']) {
    assert.equal(counts['/api/' + path], 1, path)
  }
  assert.equal(await page.locator('.mode-btn .el-icon svg').count(), 2)
  await page.locator('.mode-btn').nth(1).click()
  await page.locator('.oss-accel-toggle .el-switch.is-checked').waitFor()
})

test('匿名首页不加载账号数据，也不因读取配置弹登录框', async t => {
  const requests = []
  const page = await openPage(t, '/', (url) => {
    requests.push(url.pathname)
    if (url.pathname === '/api/auth/me') return { status: 401, json: { detail: '未登录' } }
  })
  await page.locator('.home-view').waitFor()
  assert.equal(requests.filter(x => x === '/api/auth/me').length, 1)
  assert.deepEqual(requests.filter(x => x.startsWith('/api/user/') || x.includes('unread-count')), [])
  assert.equal(await page.locator('.login-confirm-box').count(), 0)
})

test('所有页面的模板组件都已局部引入或在生产构建中注册', async t => {
  const page = await openPage(t, '/task/NOTE', () => {})
  await page.locator('.note-read-state').waitFor()
  // 用真实注册表核对编译后的全局引用，也覆盖本次浏览器未打开的页面。
  const registered = await page.locator('#app').evaluate(el => Object.keys(el.__vue_app__._context.components))
  const missing = []
  for (const filename of readdirSync('src', { recursive: true }).filter(f => f.endsWith('.vue'))) {
    const { descriptor } = parse(readFileSync(path.join('src', filename), 'utf8'), { filename })
    if (!descriptor.template) continue
    const bindings = descriptor.scriptSetup ? compileScript(descriptor, { id: filename }).bindings : {}
    const { code, errors } = compileTemplate({
      source: descriptor.template.content, filename, id: filename, compilerOptions: { bindingMetadata: bindings },
    })
    assert.deepEqual(errors, [])
    for (const [, name] of code.matchAll(/_resolveComponent\("([^"]+)"/g)) {
      const pascal = name.replace(/(^|-)(\w)/g, (_, sep, c) => c.toUpperCase())
      if (!registered.includes(pascal) && !registered.includes(name)) missing.push(filename + ' / ' + name)
    }
  }
  assert.deepEqual(missing, [])
})

test('编辑器资源加载失败后可取消编辑并保留原文', async t => {
  const page = await openPage(t, '/task/NOTE', () => {})
  await page.route('**/assets/noteEditor-*.js', route => route.abort())
  await page.locator('.note-read-state button', { hasText: '编辑' }).click()
  await page.getByText(/编辑器加载失败/).waitFor()
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await page.locator('.note-read-state').getByText('Original').first().waitFor()
})

test('普通笔记预览不加载编辑器和图表，打开编辑器后全屏观察器仍生效', async t => {
  const page = await openPage(t, '/task/NOTE', () => {})
  const edit = page.locator('.note-read-state button', { hasText: '编辑' })
  await edit.waitFor()
  await reportAssets(t, page, '笔记预览')
  const assets = () => [...pageAssets.get(page)]
  assert.ok(!assets().some(u => /\/(noteEditor|mermaid\.core)-/.test(u)))
  await edit.click()
  await page.locator('.cm-content[contenteditable]').first().waitFor()
  assert.ok(assets().some(u => /\/noteEditor-/.test(u)))
  const editor = page.locator('.note-md-editor').first()
  await editor.evaluate(node => node.classList.add('md-editor-fullscreen'))
  await page.locator('body.note-editor-is-fullscreen').waitFor()
  await editor.evaluate(node => node.classList.remove('md-editor-fullscreen'))
  await page.locator('body.note-editor-is-fullscreen').waitFor({ state: 'detached' })
})

test('含 Mermaid 的笔记按需绘图', async t => {
  const page = await openPage(t, '/task/NOTE', url => {
    if (!url.pathname.endsWith('/NOTE/note')) return
    return { json: { notes: [{ ...note, content: '# 示例\n\n```mermaid\ngraph TD\n  A[开始] --> B[结束]\n```' }], can_create: true } }
  })
  await page.locator('.md-editor-mermaid svg').first().waitFor({ timeout: 12000 })
  assert.match(await page.locator('.md-editor-mermaid').first().textContent(), /开始/)
})

const optimized = {
  ...task('OPT'), transcript: '长正文'.repeat(10000),
  optimized_text: '旧结果', optimized_updated_at: 'v1', optimization_status: 'idle',
  content_availability: { optimized: true, raw: true },
}

test('转写正文按空行分段，保留句内换行，阅读模式沿用中文字体并可单独放大', async t => {
  const sample = '通风与能耗\r\n外循环\r\n  \r\n驻车测试'
  const page = await openPage(t, '/task/PROSE', url => {
    if (url.pathname === '/api/tasks/PROSE') return { json: { ...optimized, task_id: 'PROSE', optimized_text: sample } }
  })
  const article = page.locator('.text-content:visible .transcript-prose')
  await article.waitFor()
  assert.deepEqual(await article.locator('p').allTextContents(), ['通风与能耗\n外循环', '驻车测试'])
  const fonts = await page.evaluate(async () => {
    await document.fonts.ready
    return [...document.fonts].filter(face => face.family.includes('Noto SC') && face.status === 'loaded').length
  })
  assert.equal(fonts, 2)
  const measure = target => target.evaluate(el => {
    const s = getComputedStyle(el)
    return [s.fontFamily, s.fontSize, s.lineHeight, s.letterSpacing]
  })
  const indents = paragraphs => paragraphs.evaluateAll(nodes => nodes.map(el => getComputedStyle(el).textIndent))
  assert.deepEqual(await indents(article.locator('p')), ['36px', '36px'])
  const initial = await measure(article)
  assert.match(initial[0], /Noto SC UI/)
  await page.locator('.text-content:visible [title*=阅读模式]').click()
  const reading = page.locator('.nr-doc .md-editor-preview p').first()
  await reading.waitFor()
  assert.deepEqual(await measure(reading), initial)
  await page.locator('.nr-btn-font').last().click()
  assert.equal((await measure(reading))[1], '20px')
  assert.deepEqual(await indents(reading), ['40px'])
  await page.getByTitle('段落对齐：居中').click()
  assert.deepEqual(await indents(reading), ['0px'])
  await page.getByTitle('段落对齐：靠左').click()
  await page.keyboard.press('Escape')
  assert.deepEqual(await measure(article), initial)
  await page.getByRole('button', { name: '原始转写', exact: true }).click()
  assert.deepEqual(await indents(article.locator('p')), ['0px'])
  await page.locator('.text-content:visible [title*=阅读模式]').click()
  await reading.waitFor()
  assert.deepEqual(await indents(reading), ['0px'])
})

test('重新生成只轮询状态，慢响应不叠加，临时错误后取一次新正文', async t => {
  let full = 0, summaries = 0
  const lag = gate()
  const page = await openPage(t, '/task/OPT', async url => {
    if (url.pathname !== '/api/tasks/OPT') return
    if (!url.searchParams.has('summary_only')) {
      full++
      return { json: full === 1 ? optimized : { ...optimized, optimized_text: '新结果', optimized_updated_at: 'v2' } }
    }
    summaries++
    if (summaries === 1) {
      await lag.wait
      return { json: { optimization_status: 'processing', status: 'completed' } }
    }
    if (summaries === 2) return { status: 503, json: { detail: '请稍后重试' } }
    return { json: { optimization_status: 'idle', optimized_updated_at: 'v2', status: 'completed' } }
  })
  await page.locator('.text-content:visible').hover()
  await reportAssets(t, page, '正文详情')
  await page.locator('.retry-opt-btn').click()
  await page.getByRole('button', { name: '继续生成' }).click()
  await page.getByText('优化文本重新生成中，请稍候...').waitFor()
  const first = page.waitForRequest('**/OPT?summary_only=true')
  await page.clock.fastForward(3100)
  await first
  await page.clock.fastForward(9500)
  assert.deepEqual([full, summaries], [1, 1])
  const response = page.waitForResponse('**/OPT?summary_only=true')
  lag.release()
  await (await response).finished()
  await page.waitForTimeout(80)
  const temporaryError = page.waitForResponse('**/OPT?summary_only=true')
  await page.clock.fastForward(3100)
  assert.equal((await temporaryError).status(), 503)
  await page.waitForTimeout(80)
  await page.clock.fastForward(3100)
  await page.locator('.text-content:visible .transcript-prose').getByText('新结果').waitFor()
  await page.clock.fastForward(6000)
  assert.deepEqual([full, summaries], [2, 3])
  assert.ok(await page.locator('.retry-opt-btn').isEnabled())
})

test('刷新后接续优化，版本未变化时保留原文并恢复按钮', async t => {
  let full = 0
  const page = await openPage(t, '/task/OPT', url => {
    if (url.pathname !== '/api/tasks/OPT') return
    if (url.searchParams.has('summary_only')) return { json: { status: 'completed', optimization_status: 'idle', optimized_updated_at: 'v1' } }
    full++
    return { json: { ...optimized, optimization_status: 'processing' } }
  })
  await page.locator('.retry-opt-btn:disabled').waitFor()
  await page.clock.fastForward(3100)
  await page.locator('.retry-opt-btn:enabled').waitFor()
  assert.equal(await page.locator('.text-content:visible .transcript-prose').innerText(), '旧结果')
  assert.equal(full, 1)
})

test('退出后再登录，旧账号迟到的主题、额度、未读消息和 401 不影响新账号', async t => {
  const delayed = gate()
  const pending = new Set()
  let nextUser = false
  const page = await openPage(t, '/', async url => {
    if (url.pathname === '/api/auth/guest') {
      nextUser = true
      return { json: { user: { user_no: 2, user_type: 'guest', display_name: '访客二' } } }
    }
    if (url.pathname === '/api/tasks/list') {
      if (nextUser) return { json: { total: 0, items: [] } }
      pending.add(url.pathname)
      await delayed.wait
      return { status: 401, json: { detail: '登录已过期' } }
    }
    const replies = {
      '/api/user/config': [{ theme: 'night' }, { theme: 'read' }],
      '/api/user/quota': [{ total_seconds: 100, remaining_seconds: 10 }, { total_seconds: 100, remaining_seconds: 70 }],
      '/api/feedback/unread-count': [{ unread_count: 5 }, { unread_count: 2 }],
    }
    if (!replies[url.pathname]) return
    if (nextUser) return { json: replies[url.pathname][1] }
    pending.add(url.pathname)
    await delayed.wait
    return { json: replies[url.pathname][0] }
  })
  await page.locator('.user-trigger').click()
  await page.getByText('退出登录', { exact: true }).click()
  await page.locator('.logout-confirm-danger').click()
  await page.locator('.login-trigger').click()
  await page.locator('.guest-btn').click()
  await page.locator('.home-view').waitFor()
  await page.locator('html[data-theme="read"]').waitFor()
  await page.locator('.ring-progress[stroke-dashoffset="30"]').waitFor()
  assert.equal(pending.size, 4)
  const responses = [...pending].map(key => page.waitForResponse(response => new URL(response.url()).pathname === key))
  delayed.release()
  await Promise.all(responses.map(async response => (await response).finished()))
  await page.clock.fastForward(100)
  assert.equal(await page.locator('html').getAttribute('data-theme'), 'read')
  assert.match(await page.locator('.user-trigger').getAttribute('aria-label'), /剩余额度 70%/)
  assert.equal(await page.locator('.feedback-header-badge').innerText(), '2')
  assert.equal(await page.locator('.login-confirm-box').count(), 0)
  // 当前会话真正过期时仍需退出并提示登录。
  await page.route('**/api/feedback/unread-count', route => route.fulfill({ status: 401, json: { detail: '登录已过期' } }))
  await page.clock.fastForward(31_000)
  await page.locator('.login-trigger').waitFor()
  await page.locator('.login-confirm-box').waitFor()
})

test('离开详情页后迟到的优化状态不会触发正文请求', async t => {
  const lag = gate()
  let full = 0
  const page = await openPage(t, '/task/OPT', async url => {
    if (url.pathname === '/api/tasks/list') return { json: { total: 0, items: [] } }
    if (url.pathname !== '/api/tasks/OPT') return
    if (!url.searchParams.has('summary_only')) {
      full++
      return { json: { ...optimized, optimization_status: 'processing' } }
    }
    await lag.wait
    return { json: { status: 'completed', optimization_status: 'idle', optimized_updated_at: 'v2' } }
  })
  await page.locator('.retry-opt-btn:disabled').waitFor()
  const started = page.waitForRequest('**/OPT?summary_only=true')
  await page.clock.fastForward(3100)
  await started
  await page.locator('.logo').click()
  await page.locator('.home-view').waitFor()
  const late = page.waitForResponse('**/OPT?summary_only=true')
  lag.release()
  await (await late).finished()
  await page.clock.fastForward(6100)
  assert.equal(full, 1)
})

test('重新优化超时时停止轮询并允许再次操作', async t => {
  let checks = 0
  const page = await openPage(t, '/task/OPT', url => {
    if (url.pathname !== '/api/tasks/OPT') return
    if (url.searchParams.has('summary_only')) checks++
    return { json: { ...optimized, optimization_status: 'processing' } }
  })
  await page.locator('.retry-opt-btn:disabled').waitFor()
  await page.clock.fastForward(30 * 60 * 1000 + 100)
  await page.locator('.retry-opt-btn:enabled').waitFor()
  await page.getByText('生成时间较长，请稍后刷新页面查看').waitFor()
  const count = checks
  await page.clock.fastForward(6500)
  assert.equal(checks, count)
})

test('头像圆环与进度条均按扣除预占后的可用额度更新', async t => {
  let reserved = 0
  const page = await openPage(t, '/task/NOTE', async url => {
    if (url.pathname !== '/api/user/quota') return
    return { json: { total_seconds: 100, used_seconds: 20, reserved_seconds: reserved, remaining_seconds: 80 - reserved } }
  })
  const account = page.locator('.user-trigger')
  await account.locator('.ring-progress[stroke-dashoffset="20"]').waitFor()
  reserved = 45
  await account.hover()
  await page.locator('.quota-summary').getByText('45 秒').waitFor()
  assert.equal(await account.locator('.ring-progress').getAttribute('stroke-dashoffset'), '65')
  assert.equal(await page.getByRole('progressbar', { name: '剩余额度' }).getAttribute('aria-valuenow'), '35')
  assert.equal(await page.locator('.balance strong').innerText(), '35%')
  await page.mouse.move(1, 1)
  await page.locator('.account-panel').waitFor({ state: 'hidden' })
})

test('额度头像区分用尽、不足 1% 和无限制，键盘和小屏都能打开账号操作', async t => {
  let quota = { total_seconds: 3600, remaining_seconds: 0 }
  const page = await openPage(t, '/task/NOTE', url => {
    if (url.pathname === '/api/user/quota') return { json: quota }
  })
  const account = page.locator('.user-trigger')
  const balance = page.locator('.balance strong')
  await page.setViewportSize({ width: 320, height: 560 })
  await account.locator('.ring-track').waitFor()
  assert.equal(await account.locator('.ring-progress').count(), 0)
  await account.press('Enter')
  await page.locator('.quota-rules-link:focus').waitFor()
  assert.equal(await balance.innerText(), '0%')
  await page.keyboard.press('Escape')
  assert.ok(await account.evaluate(el => el === document.activeElement))

  quota = { total_seconds: 3600, remaining_seconds: 12 }
  await account.click()
  await page.getByText('<1%', { exact: true }).waitFor()
  assert.equal(await account.locator('.ring-progress').count(), 1)
  await page.mouse.click(5, 300)
  await balance.waitFor({ state: 'hidden' })

  quota = { unlimited: true, remaining_seconds: -1 }
  await account.click()
  await page.getByText('∞ 无限制').waitFor()
  assert.equal(await account.locator('.ring-progress').getAttribute('stroke-dashoffset'), '0')
  assert.equal(await page.locator('.quota-track').count(), 0)
  await page.getByRole('button', { name: '个人主页' }).click()
  await page.waitForURL('**/profile')
  await balance.waitFor({ state: 'hidden' })
})

test('额度规则在顶栏外完整展示，关闭后可再次打开，横屏时表格可滚动', async t => {
  const page = await openPage(t, '/task/NOTE', () => {})
  const account = page.locator('.user-trigger')
  const link = page.getByRole('button', { name: '查看额度规则' })
  const dialog = page.getByRole('dialog', { name: '额度规则' })

  await account.hover()
  await link.click()
  await dialog.getByText('用户额度对比').waitFor()
  // 只断言 visible 无法检出遮罩被顶栏裁切，必须实际点击弹窗底部。
  await dialog.getByRole('button', { name: '知道了' }).click()
  await dialog.waitFor({ state: 'hidden' })

  await page.setViewportSize({ width: 844, height: 390 })
  await account.click()
  await link.click()
  await dialog.getByText('ASR 引擎对比').waitFor()
  const body = dialog.locator('.el-dialog__body')
  await body.evaluate(el => { el.scrollTop = el.scrollHeight })
  assert.ok(await body.evaluate(el => el.scrollTop > 0))
  await dialog.getByRole('button', { name: '知道了' }).click({ trial: true })
  await page.keyboard.press('Escape')
  await dialog.waitFor({ state: 'hidden' })

  await account.click()
  await link.click()
  await body.waitFor()
  assert.equal(await body.evaluate(el => el.scrollTop), 0)
  await dialog.getByRole('button', { name: '知道了' }).click()
})

test('翻页后忽略迟到的首页轮询，第二页继续轮询并按服务端顺序合并', async t => {
  const slow = gate()
  const pages = []
  const page = await openPage(t, '/', async url => {
    if (url.pathname !== '/api/tasks/list') return
    const p = url.searchParams.get('page')
    pages.push(p)
    if (pages.length === 2) await slow.wait
    const items = p === '1'
      ? [task(pages.length === 1 ? 'FIRST' : 'STALE', 'processing')]
      : pages.length === 3 ? [task('SECOND', 'queued')] : [task('NEW-A'), task('NEW-B'), task('SECOND')]
    return { json: { total: 23, items } }
  })
  const titles = page.locator('.smart-title')
  await titles.first().waitFor()
  const poll = page.waitForRequest('**/tasks/list?**')
  await page.clock.fastForward(5100)
  await poll
  await page.locator('.el-pager li').filter({ hasText: '2' }).click()
  await page.getByText('SECOND', { exact: true }).first().waitFor()
  const late = page.waitForResponse('**/tasks/list?page=1&**')
  slow.release()
  await (await late).finished()
  await page.clock.fastForward(100)
  assert.deepEqual(await titles.allTextContents(), ['SECOND'])
  await page.clock.fastForward(5100)
  await page.getByText('NEW-A', { exact: true }).first().waitFor()
  assert.deepEqual(await titles.allTextContents(), ['NEW-A', 'NEW-B', 'SECOND'])
  await page.clock.fastForward(5100)
  assert.deepEqual(pages, ['1', '1', '2', '2'])
})

test('标题重试共用一次轮询，慢响应期间不叠加请求，完成后停止', async t => {
  const slow = gate()
  let reads = 0
  const page = await openPage(t, '/', async url => {
    if (url.pathname !== '/api/tasks/list') return
    reads++
    if (reads === 2) await slow.wait
    const item = { ...task('TITLE'), smart_title: reads === 1 ? null : '生成的标题' }
    return { json: { total: 1, items: [item] } }
  })
  const retry = page.waitForResponse('**/TITLE/retry-smart-title')
  await page.locator('.action-btn-retry').first().click()
  await (await retry).finished()
  await page.getByText('智能标题重新生成中，请稍候...').waitFor()
  const poll = page.waitForRequest('**/tasks/list?**')
  await page.clock.fastForward(3100)
  await poll
  await page.clock.fastForward(6000)
  slow.release()
  await page.getByText('生成的标题', { exact: true }).first().waitFor()
  await page.clock.fastForward(6000)
  assert.equal(reads, 2)
})

for (const creating of [false, true]) {
  test((creating ? '新建' : '编辑') + '笔记保存期间继续输入，二次保存使用正式编号和新版本', async t => {
    const slow = gate()
    const writes = []
    const id = creating ? '2' : '1'
    const page = await openPage(t, '/task/NOTE', async (url, req) => {
      if (!url.pathname.startsWith('/api/tasks/NOTE/note') || req.method() === 'GET') return
      const body = req.postDataJSON()
      writes.push({ method: req.method(), path: url.pathname, ...body })
      if (writes.length === 1) await slow.wait
      return { json: { ...note, note_id: id, content: body.content, version: (body.version ?? 0) + 1 } }
    })
    const edit = page.locator('.note-read-state button', { hasText: '编辑' })
    await (creating ? page.locator('.note-tab-add') : edit).click()
    const editor = page.locator('.cm-content[contenteditable]').first()
    const save = page.locator('.note-actions button', { hasText: '保存' })
    await editor.click()
    await page.keyboard.press('Control+End')
    await page.keyboard.type('-ONE')
    const sent = page.waitForRequest(r => r.method() === (creating ? 'POST' : 'PUT') && r.url().includes('/NOTE/note'))
    await page.keyboard.press('Control+s')
    await sent
    await page.keyboard.type('-TWO')
    const first = (creating ? '' : note.content) + '-ONE'
    assert.equal(await editor.textContent(), first + '-TWO')
    slow.release()
    await page.locator('.task-note-panel .el-loading-mask').waitFor({ state: 'hidden' })
    assert.equal(await editor.isVisible(), true, '还有新稿时应该继续编辑')
    assert.equal(await editor.textContent(), first + '-TWO')
    assert.equal(await save.isEnabled(), true)
    await save.click()
    await edit.waitFor()
    const base = '/api/tasks/NOTE/note'
    assert.deepEqual(writes, [
      creating ? { method: 'POST', path: base, content: first }
        : { method: 'PUT', path: base + '/1', content: first, version: 1 },
      { method: 'PUT', path: base + '/' + id, content: first + '-TWO', version: creating ? 1 : 2 },
    ])
    await edit.click()
    assert.equal(await editor.textContent(), first + '-TWO')
    await page.locator('.note-btn-cancel').click()
    await edit.waitFor()
  })
}

test('版本冲突保留草稿，放弃修改后恢复原文', async t => {
  const page = await openPage(t, '/task/NOTE', (url, req) => {
    if (req.method() === 'PUT' && url.pathname.endsWith('/note/1')) {
      return { status: 409, json: { detail: { code: 'NOTE_VERSION_CONFLICT', message: '版本冲突' } } }
    }
  })
  const edit = page.locator('.note-read-state button', { hasText: '编辑' })
  await edit.click()
  const editor = page.locator('.cm-content[contenteditable]').first()
  await editor.click()
  await page.keyboard.press('Control+End')
  await page.keyboard.type('-draft')
  await page.locator('.note-actions button', { hasText: '保存' }).click()
  await page.getByText('保留当前草稿', { exact: true }).click()
  assert.equal(await editor.textContent(), note.content + '-draft')
  await page.locator('.note-btn-cancel').click()
  await page.getByText('放弃修改', { exact: true }).click()
  await edit.click()
  assert.equal(await editor.textContent(), note.content)
})

test('转写输入可切换并保留，任务列表可展开', async t => {
  const page = await openPage(t, '/', url => {
    if (url.pathname === '/api/tasks/list') return { json: { total: 1, items: [task('VOICE')] } }
  })
  await page.locator('.smart-title').first().waitFor()
  await page.locator('.task-columns').click()
  await page.getByText('任务ID', { exact: true }).first().waitFor()
  await page.locator('.task-columns').click()
  await page.locator('.url-input input').fill('https://b23.tv/test')
  const tabs = page.locator('.mode-btn')
  await tabs.nth(1).click()
  await page.locator('input[type=file]').setInputFiles({
    name: 'keep.wav', mimeType: 'audio/wav', buffer: Buffer.from('fixture'),
  })
  await tabs.first().click()
  assert.equal(await page.locator('.url-input input').inputValue(), 'https://b23.tv/test')
  await tabs.nth(1).click()
  await page.locator('.upload-area').getByText('keep.wav').waitFor()
})

test('OSS 预算不足沿用同一个任务完整上传到本地', async t => {
  const events = []
  const item = { ...task('OSS', 'uploading'), file_size: 6, oss_resumable: true }
  const page = await openPage(t, '/', async (url, req) => {
    switch (url.pathname) {
      case '/api/auth/me': return { json: { ...fixtures['/api/auth/me'], default_asr_model: 'doubao_v2' } }
      case '/api/asr/models': return { json: [{ id: 'doubao_v2', name: '豆包' }] }
      case '/api/user/config': return { json: { oss_accelerated: 'true' } }
      case '/api/tasks/list': return { json: { total: events.length ? 1 : 0, items: events.length ? [item] : [] } }
      case '/api/tasks/upload/init':
        events.push('init')
        return { json: { task_id: 'OSS', oss_multipart: true, part_size: 3 } }
      case '/api/tasks/upload/OSS/oss/urls':
        events.push('deny')
        return { json: { local_fallback: true } }
      case '/api/tasks/upload/OSS/oss/local':
        events.push('local')
        return { json: { chunk_size: 3, chunk_max_retries: 1 } }
      case '/api/tasks/upload/OSS/chunk':
        events.push(req.postDataBuffer().toString())
        return { json: { received_size: Number(url.searchParams.get('chunk_offset')) + 3 } }
      case '/api/tasks/upload/OSS/complete':
        events.push('done')
        item.status = 'pending'
        return { json: { status: item.status } }
    }
  })
  await page.locator('.mode-btn').nth(1).click()
  await page.locator('.oss-accel-toggle .el-switch.is-checked').waitFor()
  await page.locator('input[type=file]').setInputFiles({ name: 'OSS.mp3', mimeType: 'audio/mpeg', buffer: Buffer.from('abcxyz') })
  await page.locator('.start-btn').click()
  await page.getByText('文件上传完成，开始转写').waitFor()
  assert.deepEqual(events, ['init', 'deny', 'local', 'abc', 'xyz', 'done'])
})

test('OSS 分片并发，断网刷新后核对原文件，只续传缺失分片', async t => {
  const payload = { name: 'OSS.mp3', mimeType: 'audio/mpeg', buffer: Buffer.from('abcxyz') }
  let initiated = 0, completed = 0
  const sent = []
  const item = { ...task('OSS', 'uploading'), file_size: 6, oss_resumable: true }
  const page = await openPage(t, '/', async (url, req) => {
    switch (url.pathname) {
      case '/api/auth/me': return { json: { ...fixtures['/api/auth/me'], default_asr_model: 'doubao_v2' } }
      case '/api/asr/models': return { json: [{ id: 'doubao_v2', name: '豆包' }] }
      case '/api/user/config': return { json: { oss_accelerated: 'true' } }
      case '/api/tasks/list': return { json: { total: initiated, items: initiated ? [item] : [] } }
      case '/api/tasks/upload/init':
        initiated++
        assert.equal(url.searchParams.get('multipart'), 'true')
        return { json: { task_id: 'OSS', oss_multipart: true, part_size: 3, chunk_max_retries: 1 } }
      case '/api/tasks/upload/OSS/oss/urls':
        return { json: { urls: ['https://oss.invalid/1', 'https://oss.invalid/2'] } }
      case '/api/tasks/upload/OSS/oss/resume':
        return { json: { part_size: 3, chunk_max_retries: 1, parts: { 1: '900150983cd24fb0d6963f7d28e17f72' } } }
      case '/api/tasks/upload/OSS/oss/complete':
        completed++
        item.status = 'pending'
        return { json: { status: item.status } }
    }
  })
  const secondStarted = gate()
  await page.route('https://oss.invalid/*', async route => {
    const req = route.request()
    const headers = { 'access-control-allow-origin': '*', 'access-control-allow-methods': 'PUT',
      'access-control-allow-headers': 'Content-Type' }
    if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers })
    const data = req.postDataBuffer().toString()
    sent.push(data)
    if (data === 'abc') await secondStarted.wait
    else secondStarted.release()
    const fail = data === 'xyz' && sent.filter(x => x === 'xyz').length <= 2
    await route.fulfill({ status: fail ? 503 : 200, headers, body: '' })
  })
  await page.locator('.mode-btn').nth(1).click()
  await page.locator('.oss-accel-toggle .el-switch.is-checked').waitFor()
  await page.locator('input[type=file]').setInputFiles(payload)
  await page.locator('.start-btn').click()
  const resume = page.getByRole('button', { name: '续传', exact: true })
  await page.getByText('分片上传失败，请检查网络后继续上传').waitFor()
  await resume.waitFor()
  assert.deepEqual([...sent].sort(), ['abc','xyz','xyz'])
  assert.equal(completed, 0)
  await page.setViewportSize({ width: 390, height: 844 })
  await page.reload({ waitUntil: 'domcontentloaded' })
  const choose = async file => {
    const chooser = page.waitForEvent('filechooser')
    await resume.click()
    await (await chooser).setFiles(file)
  }
  await choose({ ...payload, buffer: Buffer.from('badxyz') })
  await page.getByText('文件内容与已上传分片不一致，请重新选择原文件').waitFor()
  assert.equal(sent.length, 3)
  await choose(payload)
  await page.locator('.job-state[data-status=pending]').waitFor()
  assert.deepEqual(sent.slice(3), ['xyz'])
  assert.equal(initiated, 1)
  assert.equal(completed, 1)
})

test('文档库默认私有，作者主动公开后直接保存', async t => {
  const requests = []
  const page = await openPage(t, '/library', (url, req) => {
    requests.push(url.pathname)
    if (url.pathname === '/api/documents/libraries' && req.method() === 'GET') {
      return { json: { total: 1, items: [{ id: 1, title: '我的文稿', is_public: false }] } }
    }
    if (url.pathname === '/api/documents/libraries') return { json: { message: '文档库创建成功' } }
  })
  await page.locator('.access-label').waitFor()
  await page.locator('.create-btn').first().click()
  const dialog = page.locator('.doc-dialog')
  await dialog.locator('input.el-input__inner').fill('公开笔记')
  assert.match(await dialog.innerText(), /仅自己和管理员可见/)
  await dialog.locator('.el-switch').click()
  assert.match(await dialog.innerText(), /所有人都能阅读/)
  const creation = page.waitForRequest(req => req.method() === 'POST' && req.url().endsWith('/documents/libraries'))
  await dialog.locator('.action-btn-retry').click()
  assert.match((await creation).postDataBuffer().toString(), /name="is_public"\s+true/)
  await dialog.waitFor({ state: 'hidden' })
  assert.ok(requests.every(url => !url.includes('/reviews')))
})

const sharedVolumes = [1, 2, 3, 4, 5].map(id => ({ id, title: '公开文集' + id, is_public: true, doc_count: 12 }))
for (const role of ['anonymous', 'guest', 'user', 'admin', 'top']) {
  test('共享推荐和任务列表独立显示 · ' + role, async t => {
    const page = await openPage(t, '/', url => {
      if (url.pathname === '/api/auth/me') return role === 'anonymous'
        ? { status: 401, json: { detail: '未登录' } }
        : { json: { ...fixtures['/api/auth/me'], user_type: role } }
      if (url.pathname === '/api/tasks/list') return { json: { items: [task('VOICE')], total: 1 } }
      if (url.pathname === '/api/documents/libraries/shared') return {
        json: { items: [{ id: 9, title: '私人文集', doc_count: 1, is_public: false }, ...sharedVolumes] },
      }
    })
    const books = page.locator('.shared-shelf .volume')
    await books.first().waitFor()
    if (role !== 'anonymous') {
      await page.locator('.jobs .job').first().waitFor()
      assert.equal(await page.locator('.jobs + .shared-shelf').count(), 1)
    } else {
      assert.equal(await page.locator('.jobs').count(), 0)
    }
    assert.equal(await books.count(), 3)
    assert.match(await books.first().innerText(), /公开文集1/)
    await page.getByText('换一组').click()
    assert.match(await books.first().innerText(), /公开文集3/)
    assert.equal(await books.first().getAttribute('href'), '/library/3?tab=shared')
  })
}

test('任务详情底部也有共享推荐，加载失败可重试', async t => {
  let attempt = 0
  const page = await openPage(t, '/task/NOTE', url => {
    if (url.pathname === '/api/documents/libraries/shared') {
      return ++attempt === 1 ? { status: 503, json: { detail: '服务暂不可用' } } : { json: { items: sharedVolumes } }
    }
  })
  await page.locator('.task-detail-view .shared-shelf button').filter({hasText:'重新加载'}).click()
  await page.locator('.shared-shelf .volume').first().waitFor()
  assert.equal(await page.locator('.result-card').count(), 1)
})

test('任务页与全屏阅读共用一个助手入口，Esc 先关闭助手再退出阅读', async t => {
  const page = await openPage(t, '/task/NOTE', url => {
    if (url.pathname === '/api/agent/config') return { json: { enabled: true } }
  })
  const ask = page.locator('.reader-quick-rail .ask-reader')
  const reader = page.locator('.note-reading')
  const panel = page.locator('.agent-panel')
  for (const [width, height] of [[1440, 900], [390, 844], [844, 390]]) {
    await page.setViewportSize({ width, height })
    await ask.waitFor()
    assert.equal(await page.locator('.agent-ball').isVisible(), false)
    await page.locator('.reader-quick-rail [aria-label="进入阅读模式"]').click()
    await reader.waitFor()
    await ask.click()
    await panel.locator('textarea').waitFor()
    await page.keyboard.press('Escape')
    await panel.waitFor({ state: 'hidden' })
    assert.ok(await reader.isVisible())
    assert.ok(await ask.isVisible())
    await page.keyboard.press('Escape')
    await reader.waitFor({ state: 'hidden' })
  }
})

test('共享书封跟随文集，可切换原图，不影响个人文档库', async t => {
  const page = await openPage(t, '/', url => {
    if (url.pathname === '/api/documents/libraries/shared') {
      return { json: { total: 1, items: [{ ...sharedVolumes[2], cover_path: '/river-voice.webp' }] } }
    }
    if (url.pathname === '/api/documents/libraries') {
      return { json: { total: 1, items: [{ id: 8, title: '个人文稿', cover_path: '/river-dawn.webp' }] } }
    }
  })
  const binding = await page.locator('.volume .binding').first().getAttribute('class')
  await page.locator('.shared-shelf header a').click()
  assert.equal(await page.locator('.library-card .binding').getAttribute('class'), binding)
  await page.locator('.covers-toggle').click()
  assert.equal(await page.locator('.cover-img').getAttribute('src'), '/river-voice.webp')
  await page.locator('.covers-toggle').click()
  await page.locator('.library-card .binding').waitFor()
  await page.getByRole('button', { name: '我的文档库' }).click()
  await page.locator('.card-title').getByText('个人文稿').waitFor()
  assert.equal(await page.locator('.cover-img').getAttribute('src'), '/river-dawn.webp')
})

test('斜杠聚焦搜索，在转写输入中保留原按键', async t => {
  const page = await openPage(t, '/', () => {})
  await page.locator('.url-input input').waitFor()
  await page.keyboard.press('/')
  assert.ok(await page.locator('.header-search input').evaluate(el => el === document.activeElement))
  await page.locator('.url-input input').press('/')
  assert.equal(await page.locator('.url-input input').inputValue(), '/')
})

test('首页使用 Manrope 字标，导航区分当前栏目，窄屏保留主页入口', async t => {
  const page = await openPage(t, '/', () => {})
  const brand = page.getByRole('link', { name: 'Y2W 首页' })
  await brand.waitFor()
  const signature = () => brand.evaluate(el => {
    const symbol = getComputedStyle(el, '::before')
    const letters = getComputedStyle(el, '::after')
    return [symbol.backgroundImage, letters.content, letters.display]
  })
  const [icon, wordmark, display] = await signature()
  assert.match(icon, /favicon\.svg/)
  assert.equal(wordmark, '"y2w"')
  assert.notEqual(display, 'none')
  assert.equal(await brand.getAttribute('href'), '/')
  assert.equal(await page.locator('link[rel=icon]').getAttribute('href'), '/favicon.svg?flight')
  const fonts = await page.evaluate(async () => {
    const img = new Image()
    img.src = '/favicon.svg?flight'
    await img.decode()
    const faces = await document.fonts.load('800 24px "Manrope Variable"', 'y2w')
    return faces.map(face => face.status)
  })
  assert.deepEqual(fonts, ['loaded'])
  const nav = await page.locator('.nav-text').evaluateAll(items => items.map(item => {
    const style = getComputedStyle(item)
    return [style.fontSize, style.fontWeight, style.letterSpacing]
  }))
  assert.deepEqual(nav, [['15px', '600', '0.75px'], ['15px', '400', '0.75px']])
  await page.setViewportSize({ width: 320, height: 720 })
  assert.equal((await signature())[2], 'none')
  await brand.click({ trial: true })
})

test('CreateHubs 只在文集右侧显示，键盘可识别并在新标签页打开', async t => {
  const page = await openPage(t, '/', url => {
    if (url.pathname === '/api/auth/me') return { status: 401, json: {} }
  })
  const hub = page.getByRole('link', { name: /CreateHubs 作品展厅/ })
  await hub.waitFor()
  assert.equal(await hub.count(), 1)
  assert.equal(await page.locator('.header-nav a[href="/library"] + .hub-link').count(), 1)
  assert.equal(await hub.getAttribute('href'), 'https://private.ai-y2w.com/?from=y2w')
  assert.equal(await hub.getAttribute('target'), '_blank')
  assert.match(await hub.getAttribute('rel'), /noopener/)
  await page.getByRole('link', { name: '文集', exact: true }).focus()
  await page.keyboard.press('Tab')
  await hub.locator('.hub-hint').waitFor()
  for (const width of [801, 641, 390, 376, 320]) {
    await page.setViewportSize({ width, height: 844 })
    await hub.click({ trial: true })
    const fits = await page.locator('.login-trigger').evaluate(button => {
      const box = button.getBoundingClientRect()
      return box.right <= innerWidth && box.height < 40
    })
    assert.ok(fits, '登录入口在 ' + width + 'px 宽度下应完整显示')
  }
})
