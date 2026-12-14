// 离线浏览器回归。只访问构建产物，按指定次序返回接口响应。
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import path from 'node:path'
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

async function openPage(t, routePath, respond) {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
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
    const file = url.pathname.startsWith('/assets/') ? url.pathname : 'index.html'
    return route.fulfill({ path: path.join(dist, file) })
  })
  if (routePath === '/') await page.clock.install()
  await page.goto('http://app.test' + routePath, { waitUntil: 'domcontentloaded' })
  return page
}

// 主动放行迟到的请求，避免用固定延迟猜测响应顺序。
function gate() {
  let release
  const wait = new Promise(resolve => { release = resolve })
  return { wait, release }
}

test('查看额度时刷新预占，电量按可用额度计算', async t => {
  let reserved = 0
  const page = await openPage(t, '/task/NOTE', async url => {
    if (url.pathname !== '/api/user/quota') return
    return { json: { total_seconds: 100, used_seconds: 20, reserved_seconds: reserved, remaining_seconds: 80 - reserved } }
  })
  const battery = page.locator('.quota-battery')
  await battery.getByText('80%').waitFor()
  reserved = 45
  await battery.hover()
  await page.locator('.quota-tooltip').getByText('45 秒').waitFor()
  assert.equal(await battery.locator('.battery-text').innerText(), '35%')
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
