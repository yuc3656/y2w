/**
 * 站内助手 / 首页的浏览器级验证（Playwright）。
 *
 * 为什么需要它：`npm run build` 通过 ≠ 页面能跑。抽公共逻辑时曾漏掉一个 import，
 * 构建完全不报错，但浏览器里 setup 阶段就 ReferenceError、整页白屏。
 * 这个脚本会真的打开页面、收集 console/pageerror，并检查关键元素与计算样式。
 *
 * 用法（token 与 taskId 由外部注入）：
 *   $env:VERIFY_TOKEN="<cookie 值>"; $env:VERIFY_TASK="<task_id>"
 *   node scripts/verify-agent-ui.mjs
 */
import { mkdirSync } from 'node:fs'
import { chromium } from 'playwright'

const BASE = process.env.VERIFY_BASE || 'http://127.0.0.1:3000'
const TOKEN = process.env.VERIFY_TOKEN || ''
const TASK_ID = process.env.VERIFY_TASK || ''
const COOKIE_NAME = process.env.VERIFY_COOKIE || 'y2w_token_3000'

const results = []
function check(name, ok, detail = '') {
  results.push({ name, ok, detail })
  console.log(`${ok ? '✅ PASS' : '❌ FAIL'}  ${name}${detail ? `  — ${detail}` : ''}`)
}

function watchErrors(page, sink) {
  page.on('pageerror', err => sink.push(`pageerror: ${err.message}`))
  page.on('console', msg => {
    if (msg.type() !== 'error') return
    const text = msg.text().slice(0, 200)
    // "Failed to load resource" 多半是关页面时打断了 5 秒轮询/SSE，
    // 单独归类，不和真正的未捕获异常混在一起
    if (/Failed to load resource/i.test(text)) sink.push(`resource: ${text}`)
    else sink.push(`console.error: ${text}`)
  })
  page.on('requestfailed', req => {
    const failure = req.failure()?.errorText || ''
    sink.push(`requestfailed: ${failure} ${req.url().slice(0, 120)}`)
  })
}

// 截图落在 .verify/ 下（已 gitignore），不污染仓库根目录
mkdirSync('.verify', { recursive: true })
const shot = (name) => `.verify/${name}`

const browser = await chromium.launch()

try {
  /* ================= 桌面端 ================= */
  console.log('\n──── 桌面 1440×900 ────')
  const desktop = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  if (TOKEN) {
    await desktop.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
  }
  const page = await desktop.newPage()
  const desktopErrors = []
  watchErrors(page, desktopErrors)

  await page.goto(`${BASE}/`, { waitUntil: 'networkidle', timeout: 45000 })

  // 1) 首页内容是否渲染（白屏回归的第一判据）
  const homeText = await page.locator('.home-view').innerText().catch(() => '')
  check('首页 .home-view 已渲染且非空', homeText.length > 20, `${homeText.length} 字符`)
  check('首页出现「音视频转文本」标题', homeText.includes('音视频转文本'))
  check('首页出现网址输入框', (await page.locator('input[placeholder*="粘贴视频链接"]').count()) > 0)

  const bodyHeight = await page.evaluate(() => document.body.scrollHeight)
  check('首页有实际高度（不是白屏）', bodyHeight > 400, `body 高 ${bodyHeight}px`)


  // 失败任务在列表里也要有「查看」入口
  const failedRow = await page.evaluate(() => {
    const rows = Array.from(document.querySelectorAll('.el-table__row'))
    const failed = rows.find(r => (r.innerText || '').includes('失败'))
    if (!failed) return null
    const btns = Array.from(failed.querySelectorAll('button')).map(b => (b.innerText || '').trim())
    return { buttons: btns, hasView: btns.some(t => t.includes('查看')) }
  })
  if (!failedRow) {
    check('失败任务行存在（无则跳过查看按钮断言）', true, '当前列表无失败任务')
  } else {
    check('失败任务行有「查看」按钮', failedRow.hasView, `按钮: ${failedRow.buttons.join(' / ')}`)
  }

  // 2) 助手悬浮球存在
  const ball = page.locator('button.agent-ball')
  const ballVisible = await ball.isVisible().catch(() => false)
  check('助手悬浮球可见', ballVisible)

  // 3) 打开面板：检查背景是否不透明（用户反馈"后面内容透出来"）
  if (ballVisible) {
    await ball.click()
    await page.waitForTimeout(400)
    const panel = page.locator('section.agent-panel')
    check('助手面板已打开', await panel.isVisible())

    const bg = await panel.evaluate(el => getComputedStyle(el).backgroundColor)
    const alpha = (() => {
      const m = /rgba?\(([^)]+)\)/.exec(bg)
      if (!m) return 1
      const parts = m[1].split(',').map(x => parseFloat(x))
      return parts.length >= 4 ? parts[3] : 1
    })()
    check('助手面板背景不透明', alpha >= 0.99, `background=${bg} alpha=${alpha}`)

    const zIndex = await panel.evaluate(el => getComputedStyle(el).zIndex)
    check('面板层级低于全屏阅读浮层(1000)', Number(zIndex) < 1000, `z-index=${zIndex}`)

    // 4) 真实对话：发一句，等流式文本出现
    const input = page.locator('.agent-input textarea')
    await input.fill('你好，你能做什么？')
    await page.locator('button.agent-send').click()
    let replyText = ''
    for (let i = 0; i < 40; i += 1) {
      await page.waitForTimeout(500)
      replyText = (await page.locator('.agent-msg--assistant .agent-bubble').last().innerText().catch(() => '')) || ''
      if (replyText.trim().length > 10) break
    }
    check('助手返回了正文（流式渲染成功）', replyText.trim().length > 10, replyText.trim().slice(0, 60))
    await page.screenshot({ path: shot('desktop-agent.png') })
  }

  const desktopJs = desktopErrors.filter(e => !/^(resource|requestfailed):/.test(e))
  const desktopNet = desktopErrors.filter(e => /^(resource|requestfailed):/.test(e))
  check('桌面端无未捕获 JS 异常', desktopJs.length === 0, desktopJs.slice(0, 3).join(' | '))
  if (desktopNet.length) console.log(`  ℹ 资源请求失败 ${desktopNet.length} 条（多为关页面打断轮询）: ${desktopNet.slice(0, 3).join(' | ')}`)
  await page.screenshot({ path: shot('desktop-home.png'), fullPage: false })
  await desktop.close()

  /* ================= 小鲸鱼（悬浮球外观） ================= */
  //
  // 悬浮球是纯 CSS 动画画出来的，没有图片可以比对，所以用"结构 + 动画声明"来守：
  // 万一哪天被改回一个圆点、或者动画被误删，这里会红。
  console.log('\n──── 小鲸鱼 ────')
  const whaleCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } })
  if (TOKEN) await whaleCtx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
  const wpage = await whaleCtx.newPage()
  await wpage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 })
  await wpage.waitForTimeout(600)

  const whale = await wpage.evaluate(() => {
    const ball = document.querySelector('button.agent-ball')
    if (!ball) return null
    const svg = ball.querySelector('svg.agent-whale')
    if (!svg) return null
    // SVGRect 过不了 evaluate 的序列化（会变成空对象），必须摊平成普通数字
    const box = sel => {
      const el = ball.querySelector(sel)
      if (!el) return null
      const b = el.getBBox()
      return { x: b.x, y: b.y, width: b.width, height: b.height }
    }
    const anim = sel => {
      const el = ball.querySelector(sel)
      return el ? getComputedStyle(el).animationName : ''
    }
    return {
      parts: svg.querySelectorAll('*').length,
      eye: box('.whale-eye'),
      tail: box('.whale-tail'),
      body: box('.whale-body'),
      spout: box('.whale-spout'),
      anims: {
        bob: anim('.agent-whale'),
        tail: anim('.whale-tail'),
        blink: anim('.whale-eye'),
        spout: anim('.whale-spout'),
      },
    }
  })
  check('悬浮球换成了 SVG 鲸鱼', !!whale && whale.parts >= 10, whale ? `${whale.parts} 个部件` : '没找到 .agent-whale')
  check(
    '四个动作都有动画（浮动/摆尾/眨眼/喷水）',
    !!whale && Object.values(whale.anims).every(n => n && n !== 'none'),
    whale ? JSON.stringify(whale.anims) : '',
  )
  check(
    '造型约束：眼睛在尾鳍左侧（朝向没被改反）',
    !!whale && whale.eye.x + whale.eye.width <= whale.tail.x,
    whale ? `eye.x=${whale.eye.x} tail.x=${whale.tail.x}` : '',
  )
  check(
    '造型约束：水柱在身体上方',
    !!whale && whale.spout.y + whale.spout.height < whale.body.y,
    whale ? `spout底=${(whale.spout.y + whale.spout.height).toFixed(1)} body顶=${whale.body.y}` : '',
  )
  await whaleCtx.close()

  // 系统开了"减少动态效果"时必须静止，但鲸鱼还在
  const calmCtx = await browser.newContext({ viewport: { width: 1280, height: 800 }, reducedMotion: 'reduce' })
  if (TOKEN) await calmCtx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
  const calmPage = await calmCtx.newPage()
  await calmPage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 })
  await calmPage.waitForTimeout(400)
  const calm = await calmPage.evaluate(() => {
    const ball = document.querySelector('button.agent-ball')
    if (!ball) return null
    const names = ['.agent-whale', '.whale-tail', '.whale-eye', '.whale-spout', '.spout-1']
    return {
      visible: ball.getBoundingClientRect().width > 0,
      allOff: names.every(sel => {
        const el = ball.querySelector(sel)
        return el && getComputedStyle(el).animationName === 'none'
      }),
    }
  })
  check('减少动态效果时动画全部停止', !!calm && calm.allOff)
  check('减少动态效果时鲸鱼仍在显示', !!calm && calm.visible)
  await calmCtx.close()

  /* ================= 悬浮球拖动 ================= */
  //
  // 拖动是"位置状态 + 持久化 + 面板跟随"三件事，都容易在重构时静默坏掉，
  // 所以这里真的用鼠标按住拖一遍，而不是只检查有没有绑定事件。
  console.log('\n──── 悬浮球拖动 ────')
  const dragCtx = await browser.newContext({ viewport: { width: 1280, height: 800 } })
  if (TOKEN) await dragCtx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
  const dpage = await dragCtx.newPage()
  await dpage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 })
  await dpage.waitForTimeout(500)

  // 读球的位置。注意球在面板打开时是 display:none（rect 全 0），所以只在关闭时读。
  const readBall = () => dpage.locator('button.agent-ball').boundingBox()

  /**
   * 按住球拖到目标点。拖动是"指针事件 → Vue 响应式 → DOM 重排"三段，
   * 读完 rect 之后 DOM 可能还没刷，所以这里拖完轮询等它真的动到位，
   * 而不是拍脑袋 sleep 一个固定毫秒数（那正是上一版偶发失败的原因）。
   */
  async function dragBallTo(targetX, targetY) {
    const from = await readBall()
    if (!from) throw new Error('拖动前找不到悬浮球')
    await dpage.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
    await dpage.mouse.down()
    await dpage.mouse.move(targetX, targetY, { steps: 12 })
    await dpage.mouse.up()
    let box = await readBall()
    const deadline = Date.now() + 2500
    while (Date.now() < deadline) {
      if (box && Math.hypot(box.x - from.x, box.y - from.y) > 40) break
      await dpage.waitForTimeout(80)
      box = await readBall()
    }
    return { from, to: box }
  }

  const startBox = await readBall()
  // 默认位置要"离底部远一点"：底边距视口底部至少 80px
  check(
    '默认位置离底部足够远',
    startBox && 800 - (startBox.y + startBox.height) >= 80,
    startBox ? `底边距底 ${Math.round(800 - (startBox.y + startBox.height))}px` : '',
  )

  // 拖到左上方
  const first = await dragBallTo(startBox.x - 400, startBox.y - 300)
  const movedBox = first.to
  check(
    '拖动后位置真的变了',
    movedBox && Math.abs(movedBox.x - startBox.x) > 100 && Math.abs(movedBox.y - startBox.y) > 100,
    movedBox
      ? `从 ${Math.round(startBox.x)},${Math.round(startBox.y)} 到 ${Math.round(movedBox.x)},${Math.round(movedBox.y)}`
      : '球不可见',
  )
  check('拖动松手不会误触打开面板', !(await dpage.locator('section.agent-panel').isVisible().catch(() => false)))

  const stored = await dpage.evaluate(() => localStorage.getItem('y2w-agent-ball'))
  check('位置写入了本地存储', !!stored && stored.includes('rx'), String(stored).slice(0, 40))

  // 拖到左上角之外，必须被夹在视口内（不能把球拖丢）。
  // 注意要量 .agent-host（定位容器）而不是球本身：球 hover 时 scale(1.04)，
  // 它的视觉框会比布局框大一圈并且往外偏 1~3px，看着像"越界"其实没越界。
  await dragBallTo(-500, -500)
  const clamped = await dpage.evaluate(() => {
    const host = document.querySelector('.agent-host')
    const ball = document.querySelector('button.agent-ball')
    if (!host || !ball) return null
    const h = host.getBoundingClientRect()
    return { x: h.x, y: h.y, w: ball.offsetWidth, h: ball.offsetHeight }
  })
  check(
    '拖出视口会被夹回来',
    !!clamped &&
      clamped.x >= 0 &&
      clamped.y >= 0 &&
      clamped.x + clamped.w <= 1280.5 &&
      clamped.y + clamped.h <= 800.5,
    clamped
      ? `x=${clamped.x.toFixed(1)} y=${clamped.y.toFixed(1)} 右下=${(clamped.x + clamped.w).toFixed(1)},${(clamped.y + clamped.h).toFixed(1)}`
      : '球不可见（面板意外打开了？）',
  )

  // 面板要跟着球走：打开后应该贴在球旁边（上方放得下就上方，放不下就翻到下方），
  // 而不是固定待在右下角。
  // 注意：球开着面板时是 display:none（v-show="!open"），rect 会全是 0，
  // 所以必须在点击**之前**把球的坐标记下来。
  const ballBeforeOpen = await dpage.locator('button.agent-ball').boundingBox()
  await dpage.waitForTimeout(420)
  await dpage.locator('button.agent-ball').click()
  await dpage.waitForTimeout(600)
  const follow = await dpage.evaluate(() => {
    const panel = document.querySelector('section.agent-panel')
    if (!panel) return null
    const p = panel.getBoundingClientRect()
    return {
      panel: { x: p.x, y: p.y, w: p.width, h: p.height },
      panelShown: getComputedStyle(panel).display !== 'none',
    }
  })
  const gapAbove = follow ? ballBeforeOpen.y - (follow.panel.y + follow.panel.h) : NaN
  const gapBelow = follow ? follow.panel.y - (ballBeforeOpen.y + ballBeforeOpen.height) : NaN
  // 水平"对齐"不能要求右边严丝合缝：球贴左边缘时面板右对齐会出屏，只能夹到左边。
  // 真正的不变量是"球落在面板的水平范围内（容差 40px）"，即面板确实挂在球上。
  const ballCenterX = ballBeforeOpen.x + ballBeforeOpen.width / 2
  const hInside =
    follow && ballCenterX >= follow.panel.x - 40 && ballCenterX <= follow.panel.x + follow.panel.w + 40
  check(
    '面板跟随悬浮球（贴着球、挂在球上）',
    !!follow &&
      follow.panelShown &&
      hInside &&
      ((gapAbove >= 0 && gapAbove <= 60) || (gapBelow >= 0 && gapBelow <= 60)),
    follow
      ? `球中心x=${ballCenterX.toFixed(0)} 面板x=${follow.panel.x.toFixed(0)}~${(follow.panel.x + follow.panel.w).toFixed(0)} 上方间距=${gapAbove.toFixed(0)} 下方间距=${gapBelow.toFixed(0)}`
      : '找不到面板',
  )

  // 拖动会把位置同步到账号配置（换设备也跟着走），闸门必须把它还原，
  // 否则后面几段视口会继承这个位置，测试之间互相污染。
  await dpage.evaluate(() => localStorage.removeItem('y2w-agent-ball'))
  const restored = await dpage.evaluate(async () => {
    const res = await fetch('/api/user/config/agent_ball_pos', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'include',
      body: JSON.stringify({ value: '' }),
    })
    return res.ok
  })
  check('拖动位置可在账号里清空（闸门不污染账号）', restored === true)
  await dragCtx.close()

  /* ================= 卡片交互（桩数据，不依赖 LLM） ================= */
  //
  // 这一段专门守"勾选后接着说"和"反馈必须用户点确认"：
  // 用桩的 SSE 让助手一次性吐出三种卡片，然后真的去点。
  // 不用真 LLM 是因为它每次说法都不一样，断言会抖。
  console.log('\n──── 卡片交互（桩） ────')
  const cardCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
  if (TOKEN) {
    await cardCtx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
  }
  const cpage = await cardCtx.newPage()
  const cardErrors = []
  watchErrors(cpage, cardErrors)

  const STUB_TASKS = [
    { type: 'task', task_id: 'y2w_stubaaaa1111222233334444', title: '第一篇失败的转写', status: 'failed', status_label: '失败', is_failed: true },
    { type: 'task', task_id: 'y2w_stubbbbb5555666677778888', title: '第二篇失败的转写', status: 'failed', status_label: '失败', is_failed: true },
    { type: 'task', task_id: 'y2w_stubcccc9999000011112222', title: '第三篇已完成', status: 'completed', status_label: '已完成', is_failed: false },
  ]
  const CARD_EVENTS = [
    { event: 'meta', data: { conversation_id: 'c_stub', model: 'stub', tier: 'user' } },
    { event: 'text', data: { delta: '这几个任务里你想看哪一个？' } },
    { event: 'card', data: { type: 'task_list', title: '最近 3 个任务', select: 'single', items: STUB_TASKS, actions: [
      { kind: 'ask', label: '仔细排查这个任务', template: '帮我仔细排查任务 {task_id}', requires: 'selection' },
    ] } },
    { event: 'card', data: { type: 'feedback_draft', token: 'stub-token-1234567890', category: 'suggestion', title: '支持批量导出', content: '导出目前只能一个一个来，希望支持批量。', confirm_label: '确认提交反馈', cancel_label: '我再改改', expires_in_minutes: 30 } },
    { event: 'card', data: { type: 'downloads', task_id: 'y2w_stubcccc9999000011112222', title: '第三篇已完成', items: [
      { format: 'txt', label: '纯文本', url: '/api/tasks/y2w_stubcccc9999000011112222/download/txt' },
      { format: 'srt', label: '字幕 SRT', url: '/api/tasks/y2w_stubcccc9999000011112222/download/srt' },
    ] } },
    // 设置卡片：client_apply 必须真的把主题换掉，否则就是"助手说改好了、屏幕没动"
    { event: 'card', data: { type: 'settings', title: '已更新设置', changes: [
      { key: 'theme', label: '主题', to: '阅读（暖米纸）' },
    ], client_apply: { theme: 'read' } } },
    { event: 'card', data: { type: 'library_list', title: '用户自己的文档库', scope: 'mine', items: [
      { type: 'library', library_id: 701, title: '我的第一个库', doc_count: 3, is_public: false, description: '测试库' },
      { type: 'library', library_id: 702, title: '公开的库', doc_count: 12, is_public: true, description: '' },
    ] } },
    { event: 'card', data: { type: 'feedback_detail', feedback_no: 'FB20261202ABCD1234', title: '支持批量导出',
      status: 'WAITING_USER', status_label: '等用户回复', category_label: '功能建议',
      messages: [
        { id: 1, sender_type: 'USER', content: '希望支持批量导出。' },
        { id: 2, sender_type: 'ADMIN', content: '已排期，下个版本会加。' },
      ] } },
    { event: 'card', data: { type: 'note', task_id: 'y2w_stubcccc9999000011112222', note_id: 11,
      title: '第三篇已完成', excerpt: '这段是助手写下的要点。' } },
    { event: 'done', data: { message_id: 'stub' } },
  ]
  const toSse = events => events.map(e => `data: ${JSON.stringify(e)}\n\n`).join('')

  let chatHits = 0
  await cpage.route('**/api/agent/chat**', route => {
    chatHits += 1
    const events = chatHits === 1
      ? CARD_EVENTS
      : [
          { event: 'meta', data: { conversation_id: 'c_stub', model: 'stub', tier: 'user' } },
          { event: 'text', data: { delta: '好的，我看这条。' } },
          { event: 'done', data: { message_id: 'stub2' } },
        ]
    route.fulfill({ status: 200, headers: { 'Content-Type': 'text/event-stream' }, body: toSse(events) })
  })
  // 反馈确认要拿掉真实写库：桩掉，断言只关心前端行为
  let confirmBody = null
  await cpage.route('**/api/agent/feedback/confirm', route => {
    confirmBody = route.request().postDataJSON()
    route.fulfill({ status: 201, contentType: 'application/json', body: JSON.stringify({ feedback_no: 'FB20261202ABCD1234', status: 'WAITING_ADMIN' }) })
  })

  await cpage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 })
  await cpage.waitForTimeout(800)
  await cpage.locator('button.agent-ball').click()
  await cpage.waitForTimeout(300)
  await cpage.locator('.agent-input textarea').fill('我的任务怎么样了')
  await cpage.locator('button.agent-send').click()
  await cpage.waitForTimeout(900)

  const listCard = cpage.locator('[data-card-type="task_list"]').last()
  check('任务列表卡片渲染', await listCard.isVisible().catch(() => false))
  const rows = listCard.locator('.agent-card-item')
  check('任务列表行数正确', (await rows.count()) === 3, `count=${await rows.count()}`)

  const actionBtn = listCard.locator('[data-action="仔细排查这个任务"]').first()
  check('未选中时动作按钮禁用', await actionBtn.isDisabled().catch(() => false))

  await rows.first().locator('.agent-card-pick').click()
  await cpage.waitForTimeout(200)
  check('点击一行后进入选中态', (await rows.first().getAttribute('data-selected')) === '1')
  check('选中后动作按钮可用', !(await actionBtn.isDisabled().catch(() => true)))

  await actionBtn.click()
  await cpage.waitForTimeout(900)
  const userBubbles = await cpage.locator('.agent-msg--user .agent-bubble').allInnerTexts()
  const lastUser = (userBubbles[userBubbles.length - 1] || '').trim()
  check('勾选后能接着发消息（带任务编号）', lastUser.includes('y2w_stubaaaa1111222233334444'), lastUser.slice(0, 60))
  check('同一张卡片不会被连点两次', await actionBtn.isDisabled().catch(() => false))
  await cpage.screenshot({ path: shot('desktop-agent-cards.png') })

  // 反馈卡：确认前不得提交
  const fbCard = cpage.locator('[data-card-type="feedback_draft"]').last()
  check('反馈卡片渲染', await fbCard.isVisible().catch(() => false))
  check('反馈卡默认未提交（没有编号）', !(await fbCard.innerText()).includes('FB2026'))
  check('确认前没有发出确认请求', confirmBody === null)
  await fbCard.locator('[data-action="confirm-feedback"]').click()
  await cpage.waitForTimeout(600)
  check('点确认后才发起提交请求', confirmBody?.token === 'stub-token-1234567890', JSON.stringify(confirmBody))
  check('提交成功后卡片显示反馈编号', (await fbCard.innerText()).includes('FB20261202ABCD1234'))
  check('提交后确认按钮消失', (await fbCard.locator('[data-action="confirm-feedback"]').count()) === 0)

  // 下载卡
  const dlCard = cpage.locator('[data-card-type="downloads"]').last()
  check('下载卡片渲染链接', (await dlCard.locator('a[data-format]').count()) === 2)
  const href = await dlCard.locator('a[data-format="srt"]').getAttribute('href')
  check('下载链接指向正确端点', href === '/api/tasks/y2w_stubcccc9999000011112222/download/srt', href)

  // 设置卡：改动必须当场生效
  const stCard = cpage.locator('[data-card-type="settings"]').last()
  check('设置卡片渲染', await stCard.isVisible().catch(() => false))
  const theme = await cpage.evaluate(() => document.documentElement.getAttribute('data-theme'))
  check('设置卡里的主题当场生效（不用刷新）', theme === 'read', `data-theme=${theme}`)
  const changedText = await stCard.innerText()
  check('设置卡列出改动项', changedText.includes('主题') && changedText.includes('阅读'))

  // 文档库卡
  const libCard = cpage.locator('[data-card-type="library_list"]').last()
  check('文档库卡片渲染', await libCard.isVisible().catch(() => false))
  check('文档库行数正确', (await libCard.locator('.agent-card-item').count()) === 2)

  // 反馈详情卡
  const fbdCard = cpage.locator('[data-card-type="feedback_detail"]').last()
  check('反馈详情卡渲染消息', (await fbdCard.locator('.feedback-msg').count()) === 2)
  check('管理员回复有区分样式', (await fbdCard.locator('.feedback-msg.is-admin').count()) === 1)

  // 笔记卡
  const noteCard = cpage.locator('[data-card-type="note"]').last()
  check('笔记卡渲染摘要', (await noteCard.innerText()).includes('要点'))

  const cardJs = cardErrors.filter(e => !/^(resource|requestfailed):/.test(e))
  check('卡片交互无未捕获 JS 异常', cardJs.length === 0, cardJs.slice(0, 3).join(' | '))
  await cardCtx.close()

  /* ================= 移动端 ================= */
  console.log('\n──── 移动 390×844 ────')
  const mobile = await browser.newContext({
    viewport: { width: 390, height: 844 },
    isMobile: true,
    hasTouch: true,
    deviceScaleFactor: 3,
  })
  if (TOKEN) {
    await mobile.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
  }
  const mpage = await mobile.newPage()
  const mobileErrors = []
  watchErrors(mpage, mobileErrors)

  await mpage.goto(`${BASE}/`, { waitUntil: 'networkidle', timeout: 45000 })
  const mText = await mpage.locator('.home-view').innerText().catch(() => '')
  check('[移动] 首页已渲染', mText.length > 20, `${mText.length} 字符`)

  const mBall = mpage.locator('button.agent-ball')
  const mBallBox = await mBall.boundingBox().catch(() => null)
  check('[移动] 悬浮球可见', !!mBallBox)
  if (mBallBox) {
    const onLeft = mBallBox.x + mBallBox.width / 2 < 390 / 2
    check('[移动] 悬浮球在左半屏（避让右下角阅读快捷栏）', onLeft,
      `x=${Math.round(mBallBox.x)} w=${Math.round(mBallBox.width)}`)
  }

  // 打开面板检查不透明（移动端抽屉）
  if (mBallBox) {
    await mBall.click()
    await mpage.waitForTimeout(400)
    const mPanel = mpage.locator('section.agent-panel')
    const mbg = await mPanel.evaluate(el => getComputedStyle(el).backgroundColor).catch(() => '')
    const malpha = (() => {
      const m = /rgba?\(([^)]+)\)/.exec(mbg)
      if (!m) return 1
      const parts = m[1].split(',').map(x => parseFloat(x))
      return parts.length >= 4 ? parts[3] : 1
    })()
    check('[移动] 面板背景不透明', malpha >= 0.99, `background=${mbg}`)
    await mpage.screenshot({ path: shot('mobile-agent.png') })
    await mpage.keyboard.press('Escape')
    await mpage.waitForTimeout(300)
  }
  await mpage.screenshot({ path: shot('mobile-home.png') })

  // 任务页：悬浮球与阅读快捷栏是否重叠
  if (TASK_ID) {
    await mpage.goto(`${BASE}/task/${TASK_ID}`, { waitUntil: 'domcontentloaded', timeout: 45000 })
    await mpage.waitForTimeout(1200)
    const rail = mpage.locator('.reader-quick-rail')
    const railVisible = await rail.isVisible().catch(() => false)
    const railBox = railVisible ? await rail.boundingBox().catch(() => null) : null
    const ball2 = await mpage.locator('button.agent-ball').boundingBox().catch(() => null)
    if (!railVisible || !railBox) {
      check('[移动] 任务页快捷栏未渲染（无重叠可能）', true, 'rail 不可见')
    } else if (!ball2) {
      check('[移动] 任务页悬浮球不可见', true, 'ball 不可见')
    } else {
      const overlap = !(
        railBox.x + railBox.width < ball2.x ||
        ball2.x + ball2.width < railBox.x ||
        railBox.y + railBox.height < ball2.y ||
        ball2.y + ball2.height < railBox.y
      )
      check('[移动] 悬浮球与阅读快捷栏不重叠', !overlap,
        `rail=(${Math.round(railBox.x)},${Math.round(railBox.y)} ${Math.round(railBox.width)}×${Math.round(railBox.height)}) ` +
        `ball=(${Math.round(ball2.x)},${Math.round(ball2.y)})`)
    }
    await mpage.screenshot({ path: shot('mobile-task.png') })
  }

  const mobileJs = mobileErrors.filter(e => !/^(resource|requestfailed):/.test(e))
  const mobileNet = mobileErrors.filter(e => /^(resource|requestfailed):/.test(e))
  check('[移动] 无未捕获 JS 异常', mobileJs.length === 0, mobileJs.slice(0, 3).join(' | '))
  if (mobileNet.length) console.log(`  ℹ 资源请求失败 ${mobileNet.length} 条: ${mobileNet.slice(0, 3).join(' | ')}`)
  await mobile.close()
  /* ================= 桌面任务页：悬浮球 vs 阅读快捷栏 ================= */
  if (TASK_ID) {
    console.log('\n──── 桌面任务页 ----')
    try {
    const tctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    if (TOKEN) await tctx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
    const tpage = await tctx.newPage()
    const taskErrors = []
    watchErrors(tpage, taskErrors)
    // 任务页每 5 秒轮询，networkidle 永远等不到 → 用 domcontentloaded
    await tpage.goto(`${BASE}/task/${TASK_ID}`, { waitUntil: 'domcontentloaded', timeout: 45000 })
    await tpage.waitForTimeout(1200)
    check('[桌面任务页] 页面已渲染', (await tpage.locator('body').innerText()).length > 100)
    const rail = await tpage.locator('.reader-quick-rail').boundingBox().catch(() => null)
    const ball = await tpage.locator('button.agent-ball').boundingBox().catch(() => null)
    if (!rail || !ball) {
      check('[桌面任务页] 快捷栏或悬浮球未同时出现（无重叠）', true,
        `rail=${rail ? '有' : '无'} ball=${ball ? '有' : '无'}`)
    } else {
      const overlap = !(
        rail.x + rail.width < ball.x || ball.x + ball.width < rail.x ||
        rail.y + rail.height < ball.y || ball.y + ball.height < rail.y
      )
      check('[桌面任务页] 悬浮球与快捷栏不重叠', !overlap,
        `rail=(${Math.round(rail.x)},${Math.round(rail.y)}) ball=(${Math.round(ball.x)},${Math.round(ball.y)})`)
    }
    const jsErr = taskErrors.filter(e => !/^(resource|requestfailed):/.test(e))
    check('[桌面任务页] 无未捕获 JS 异常', jsErr.length === 0, jsErr.slice(0, 2).join(' | '))

    /* ---- 笔记面板：点「编辑」必须真的进编辑态 ----
     *
     * 这个断言是为一个真实 bug 补的：笔记目录搬进阅读侧栏时，`closeCatalog()`
     * 的定义被删了，但 5 个调用点留在原地。`startEditing()` 第一句就是它，
     * 于是 ReferenceError 在设置编辑态之前抛出 —— 点「编辑」毫无反应，
     * 而创建/删除因为状态先赋值，看起来"成功"。构建和原有断言全都发现不了。
     */
    const noteMarker = '# 自检笔记 VERIFY_UI'
    const seeded = await tpage.evaluate(async ({ taskId, content }) => {
      try {
        const res = await fetch(`/api/tasks/${taskId}/note`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: JSON.stringify({ content }),
        })
        if (!res.ok) return null
        return await res.json()
      } catch {
        return null
      }
    }, { taskId: TASK_ID, content: noteMarker })

    if (!seeded) {
      check('[笔记] 能创建测试笔记', false, '接口调用失败，跳过后续断言')
    } else {
      const noteTab = tpage.locator('.view-mode-tab', { hasText: '笔记' }).first()
      if (await noteTab.count()) {
        await noteTab.click()
        await tpage.waitForTimeout(1000)
      }
      await tpage.locator('.task-note-panel button', { hasText: '重新加载' }).first()
        .click({ timeout: 3000 }).catch(() => {})
      await tpage.waitForTimeout(800)

      const editBtn = tpage.locator('.note-read-state button', { hasText: '编辑' }).first()
      const hasEdit = (await editBtn.count()) > 0
      check('[笔记] 阅读态出现「编辑」按钮', hasEdit)
      if (hasEdit) {
        const beforeErr = taskErrors.length
        await editBtn.click()
        await tpage.waitForTimeout(900)
        const inEditor = await tpage.locator('.note-editor-state').isVisible().catch(() => false)
        check('[笔记] 点「编辑」进入编辑态', inEditor)
        const newErr = taskErrors.slice(beforeErr).filter(e => !/^(resource|requestfailed):/.test(e))
        check('[笔记] 编辑没有抛 JS 异常', newErr.length === 0, newErr.slice(0, 2).join(' | '))

        // 没做任何改动时点「取消」必须直接退出编辑态（曾经毫无反应：
        // confirmDiscard 在干净情况下只返回 true，不会调 discardChanges）
        await tpage.locator('.note-editor-state button', { hasText: '取消' }).first()
          .click({ timeout: 3000 }).catch(() => {})
        await tpage.waitForTimeout(600)
        const backToRead = await tpage.locator('.note-read-state').isVisible().catch(() => false)
        const stillEditor = await tpage.locator('.note-editor-state').count()
        check('[笔记] 无改动时「取消」能退出编辑态', backToRead && stillEditor === 0,
          `阅读态=${backToRead} 残留编辑态=${stillEditor}`)
      }

      // 清理：只删自己刚种的那篇
      const removed = await tpage.evaluate(async ({ taskId }) => {
        try {
          const res = await fetch(`/api/tasks/${taskId}/note`, { credentials: 'include' })
          if (!res.ok) return false
          const data = await res.json()
          const mine = (data.notes || []).find(n => (n.content || '').includes('自检笔记 VERIFY_UI'))
          if (!mine) return false
          const del = await fetch(`/api/tasks/${taskId}/note/${mine.note_id}?version=${mine.version}`, {
            method: 'DELETE',
            credentials: 'include',
          })
          return del.ok || del.status === 204
        } catch {
          return false
        }
      }, { taskId: TASK_ID })
      check('[笔记] 测试笔记已清理', removed === true)
    }
    await tpage.screenshot({ path: shot('desktop-task.png') })
    await tctx.close()
    } catch (err) {
      check('[桌面任务页] 检查未完成', false, String(err.message).slice(0, 160))
    }
  }



  /* ================= 失败任务「查看」按钮（接口打桩，确定性） ================= */
  console.log('\n──── 失败任务查看入口 ----')
  try {
    const fctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    if (TOKEN) await fctx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
    const fpage = await fctx.newPage()
    // 首页列表只显示最新 20 条，用打桩确保一定有一条失败任务
    await fpage.route('**/api/tasks/list**', route => route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        total: 1,
        page: 1,
        page_size: 20,
        items: [{
          task_id: 'y2w_stubfailed0000000000000000',
          task_type: 'url',
          source_url: 'https://www.bilibili.com/video/BV1Jraq6QEjx/',
          smart_title: '打桩的失败任务',
          original_filename: 'pending_url_extract',
          file_path: '',
          status: 'failed',
          asr_model: 'sensevoice',
          error_message: '处理异常（TimeoutError: read operation timed out），请稍后重试',
          user_no: 10001,
          duration: 368,
          file_size: 0,
          created_at: new Date().toISOString(),
          updated_at: new Date().toISOString(),
        }],
      }),
    }))
    await fpage.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 })
    await fpage.waitForTimeout(1500)

    const row = await fpage.evaluate(() => {
      const r = Array.from(document.querySelectorAll('.el-table__row'))
        .find(el => (el.innerText || '').includes('打桩的失败任务'))
      if (!r) return null
      return { buttons: Array.from(r.querySelectorAll('button')).map(b => (b.innerText || '').trim()) }
    })
    check('失败任务行已渲染', !!row, row ? row.buttons.join(' / ') : '未找到行')
    check('失败任务行有「查看」按钮', !!row && row.buttons.some(t => t.includes('查看')),
      row ? row.buttons.join(' / ') : '-')

    if (row && row.buttons.some(t => t.includes('查看'))) {
      await fpage.locator('.el-table__row', { hasText: '打桩的失败任务' })
        .getByRole('button', { name: /查看/ }).click()
      await fpage.waitForTimeout(1200)
      const path = new URL(fpage.url()).pathname
      check('点「查看」进入任务详情页', path.includes('/task/y2w_stubfailed'), path)
    }
    await fctx.close()
  } catch (err) {
    check('失败任务查看入口检查未完成', false, String(err.message).slice(0, 160))
  }

  /* ================= 横屏手机：球 vs 快捷栏 ================= */
  if (TASK_ID) {
    console.log('\n──── 横屏手机 844×390 ----')
    try {
      const lctx = await browser.newContext({
        viewport: { width: 844, height: 390 },
        isMobile: true,
        hasTouch: true,
        deviceScaleFactor: 3,
      })
      if (TOKEN) await lctx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
      const lpage = await lctx.newPage()
      const lErrors = []
      watchErrors(lpage, lErrors)
      await lpage.goto(`${BASE}/task/${TASK_ID}`, { waitUntil: 'domcontentloaded', timeout: 45000 })
      await lpage.waitForTimeout(1500)

      const lb = await lpage.locator('button.agent-ball').boundingBox().catch(() => null)
      const lr = await lpage.locator('.reader-quick-rail').boundingBox().catch(() => null)
      check('[横屏] 悬浮球可见', !!lb, lb ? `x=${Math.round(lb.x)} y=${Math.round(lb.y)}` : '不可见')
      check('[横屏] 悬浮球在左半屏', lb ? lb.x + lb.width / 2 < 844 / 2 : false,
        lb ? `x=${Math.round(lb.x)}` : '-')
      if (lb && lr) {
        const overlap = !(
          lr.x + lr.width < lb.x || lb.x + lb.width < lr.x ||
          lr.y + lr.height < lb.y || lb.y + lb.height < lr.y
        )
        check('[横屏] 悬浮球与快捷栏不重叠', !overlap,
          `rail=(${Math.round(lr.x)},${Math.round(lr.y)} ${Math.round(lr.width)}×${Math.round(lr.height)}) ` +
          `ball=(${Math.round(lb.x)},${Math.round(lb.y)} ${Math.round(lb.width)}×${Math.round(lb.height)})`)
      } else {
        check('[横屏] 快捷栏未渲染（无重叠可能）', true, `rail=${lr ? '有' : '无'}`)
      }

      if (lb) {
        await lpage.locator('button.agent-ball').click()
        await lpage.waitForTimeout(400)
        const lp = lpage.locator('section.agent-panel')
        const lbg = await lp.evaluate(el => getComputedStyle(el).backgroundColor).catch(() => '')
        check('[横屏] 面板背景不透明', !/rgba\([^)]*,\s*0?\.\d+\)/.test(lbg), `background=${lbg}`)
        const h = await lp.evaluate(el => Math.round(el.getBoundingClientRect().height)).catch(() => 0)
        check('[横屏] 面板高度够用（>280px）', h > 280, `${h}px`)
      }
      const ljs = lErrors.filter(e => !/^(resource|requestfailed):/.test(e))
      check('[横屏] 无未捕获 JS 异常', ljs.length === 0, ljs.slice(0, 2).join(' | '))
      await lpage.screenshot({ path: shot('landscape-task.png') })
      await lctx.close()
    } catch (err) {
      check('[横屏] 检查未完成', false, String(err.message).slice(0, 160))
    }
  }

  /* ================= 首页上传回归（会建任务，结束即删） ================= */
  if (process.env.VERIFY_UPLOAD === '1') {
    console.log('\n──── 首页上传回归（HomeView 重构后）----')
    try {
    const uctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    if (TOKEN) await uctx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
    const upage = await uctx.newPage()
    const upErrors = []
    watchErrors(upage, upErrors)
    await upage.goto(`${BASE}/`, { waitUntil: 'networkidle', timeout: 45000 })

    // 切到「上传文件」模式
    const uploadMode = upage.locator('.mode-btn', { hasText: '上传文件' })
    await uploadMode.click()
    await upage.waitForTimeout(300)

    // 造一个合法的 1 秒静音 WAV（44 字节头 + PCM 数据）
    const sampleRate = 16000
    const samples = sampleRate
    const dataSize = samples * 2
    const wav = Buffer.alloc(44 + dataSize)
    wav.write('RIFF', 0); wav.writeUInt32LE(36 + dataSize, 4); wav.write('WAVE', 8)
    wav.write('fmt ', 12); wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22)
    wav.writeUInt32LE(sampleRate, 24); wav.writeUInt32LE(sampleRate * 2, 28)
    wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34)
    wav.write('data', 36); wav.writeUInt32LE(dataSize, 40)

    await upage.locator('.home-view input[type=file]').setInputFiles({
      name: 'verify-silence.wav',
      mimeType: 'audio/wav',
      buffer: wav,
    })
    await upage.waitForTimeout(400)

    const startBtn = upage.locator('.start-btn')
    await startBtn.click()

    // 等任务出现在列表里（最多 30 秒）
    let created = null
    for (let i = 0; i < 30; i += 1) {
      await upage.waitForTimeout(1000)
      created = await upage.evaluate(async () => {
        const r = await fetch('/api/tasks/list?page=1&page_size=3', { credentials: 'include' })
        if (!r.ok) return null
        const data = await r.json()
        const hit = (data.items || []).find(t => String(t.original_filename || '').includes('verify-silence'))
        return hit ? { task_id: hit.task_id, status: hit.status } : null
      })
      if (created) break
    }
    check('首页上传成功创建了任务', !!created, created ? `${created.task_id} (${created.status})` : '30 秒内未出现')

    // 清理：删掉这次验证产生的任务
    if (created) {
      const deleted = await upage.evaluate(async (id) => {
        const r = await fetch(`/api/tasks/${id}`, { method: 'DELETE', credentials: 'include' })
        return r.ok
      }, created.task_id)
      check('验证任务已清理', deleted, created.task_id)
    }
    const ujs = upErrors.filter(e => !/^(resource|requestfailed):/.test(e))
    check('上传过程无未捕获 JS 异常', ujs.length === 0, ujs.slice(0, 2).join(' | '))
    await upage.screenshot({ path: shot('desktop-upload.png') })
    await uctx.close()
    } catch (err) {
      check('首页上传回归未完成', false, String(err.message).slice(0, 160))
    }
  }
} finally {
  await browser.close()
}

const failed = results.filter(r => !r.ok)
console.log(`\n════ 结果：${results.length - failed.length}/${results.length} 通过 ════`)
if (failed.length) {
  console.log('失败项：')
  for (const f of failed) console.log(`  · ${f.name}  ${f.detail}`)
  process.exitCode = 1
}
