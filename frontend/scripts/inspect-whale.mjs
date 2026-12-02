/**
 * 小鲸鱼悬浮球的外观诊断（Playwright）。
 *
 * 悬浮球是纯 CSS 动画画出来的，改形状或关键帧之后光看代码很难判断"好不好看"，
 * 所以这个脚本把五套主题下的球各拍一张，另加一张 4 倍放大的细节图。
 * 截图落在 `.verify/whale/`（已 gitignore）。
 *
 * 用法：
 *   $env:VERIFY_TOKEN="<cookie 值>"; $env:VERIFY_BASE="http://127.0.0.1:3001"
 *   $env:VERIFY_COOKIE="y2w_token_8001"
 *   node scripts/inspect-whale.mjs
 */
import { mkdirSync } from 'node:fs'
import { chromium } from 'playwright'

const BASE = process.env.VERIFY_BASE || 'http://127.0.0.1:3000'
const TOKEN = process.env.VERIFY_TOKEN || ''
const COOKIE_NAME = process.env.VERIFY_COOKIE || 'y2w_token_3000'
const THEMES = ['graphite', 'night', 'read', 'eyecare', 'light']

const OUT = '.verify/whale'
mkdirSync(OUT, { recursive: true })

const browser = await chromium.launch()
try {
  for (const theme of THEMES) {
    // 3 倍像素密度：48px 的球在 1x 下看不清眼睛和嘴
    const ctx = await browser.newContext({ viewport: { width: 900, height: 600 }, deviceScaleFactor: 3 })
    if (TOKEN) await ctx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
    const page = await ctx.newPage()
    await page.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 })
    await page.evaluate(t => document.documentElement.setAttribute('data-theme', t), theme)
    await page.waitForTimeout(600)

    const ball = page.locator('button.agent-ball')
    if (!(await ball.isVisible().catch(() => false))) {
      console.log(`✗ ${theme}: 悬浮球不可见（未登录？）`)
      await ctx.close()
      continue
    }
    const box = await ball.boundingBox()
    // 连周围一圈一起截，能看出球与页面的关系
    await page.screenshot({
      path: `${OUT}/ball-${theme}.png`,
      clip: { x: box.x - 8, y: box.y - 8, width: box.width + 16, height: box.height + 16 },
    })

    // 取动画中段的形态（喷水最明显的那一帧）
    await page.waitForTimeout(520)
    await page.screenshot({
      path: `${OUT}/ball-${theme}-spout.png`,
      clip: { x: box.x - 8, y: box.y - 8, width: box.width + 16, height: box.height + 16 },
    })
    console.log(`✓ ${theme}: ${Math.round(box.x)},${Math.round(box.y)} ${box.width}×${box.height}`)
    await ctx.close()
  }

  // 元素自带的细节（几何、动画是否真的在跑）
  const diag = await browser.newContext({ viewport: { width: 900, height: 600 } })
  if (TOKEN) await diag.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
  const p = await diag.newPage()
  await p.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 })
  await p.waitForTimeout(500)
  const info = await p.evaluate(() => {
    const ball = document.querySelector('button.agent-ball')
    if (!ball) return null
    const svg = ball.querySelector('.agent-whale')
    const pick = sel => {
      const el = ball.querySelector(sel)
      if (!el) return null
      const cs = getComputedStyle(el)
      return { name: cs.animationName, duration: cs.animationDuration }
    }
    // 用户单位下的包围盒：判断"眼睛在左、尾鳍在右、水柱在上"这些造型约束
    const box = sel => {
      const el = ball.querySelector(sel)
      if (!el) return null
      const b = el.getBBox()
      const r = n => Math.round(n * 10) / 10
      return { x: r(b.x), y: r(b.y), w: r(b.width), h: r(b.height) }
    }
    return {
      ball: (() => { const b = ball.getBoundingClientRect(); return { w: b.width, h: b.height } })(),
      svgSize: svg ? { w: svg.getBoundingClientRect().width, h: svg.getBoundingClientRect().height } : null,
      viewBox: svg?.getAttribute('viewBox'),
      animations: {
        body: pick('.agent-whale'),
        tail: pick('.whale-tail'),
        eye: pick('.whale-eye'),
        spout: pick('.whale-spout'),
        drop: pick('.spout-1'),
      },
      parts: ball.querySelectorAll('.agent-whale *').length,
      boxes: {
        body: box('.whale-body'),
        tail: box('.whale-tail'),
        eye: box('.whale-eye'),
        mouth: box('.whale-mouth'),
        spout: box('.whale-spout'),
        belly: box('.whale-belly'),
      },
      colors: {
        body: getComputedStyle(ball.querySelector('.whale-body')).fill,
        belly: getComputedStyle(ball.querySelector('.whale-belly')).fill,
        spout: getComputedStyle(ball.querySelector('.spout-1')).fill,
      },
    }
  })
  console.log('\n几何与动画:', JSON.stringify(info, null, 2))

  // 每个主题下把球体颜色和页面底色算一次对比度：浅色主题上别糊成一片
  const luminance = css => {
    const m = /rgba?\(([^)]+)\)/.exec(css)
    if (!m) return null
    const [r, g, b] = m[1].split(',').map(Number)
    const f = c => {
      const s = c / 255
      return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
    }
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
  }
  console.log('\n球体与页面底色的对比度（≥3.0 视为图形清晰可见）:')
  for (const theme of THEMES) {
    const c2 = await browser.newContext({ viewport: { width: 900, height: 600 } })
    if (TOKEN) await c2.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
    const pg = await c2.newPage()
    await pg.goto(`${BASE}/`, { waitUntil: 'domcontentloaded', timeout: 45000 })
    await pg.evaluate(t => document.documentElement.setAttribute('data-theme', t), theme)
    await pg.waitForTimeout(200)
    const pair = await pg.evaluate(() => {
      const ball = document.querySelector('button.agent-ball')
      const body = ball.querySelector('.whale-body')
      return {
        bodyFill: getComputedStyle(body).fill,
        ballBg: getComputedStyle(ball).backgroundColor,
        pageBg: getComputedStyle(document.body).backgroundColor,
      }
    })
    const lb = luminance(pair.bodyFill)
    const lp = luminance(pair.pageBg)
    const lbg = luminance(pair.ballBg)
    const ratio = (a, b) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
    console.log(
      `  ${theme.padEnd(9)} 身体/${'球底'} = ${ratio(lb, lbg).toFixed(2)}  身体/页面 = ${ratio(lb, lp).toFixed(2)}`,
    )
    await c2.close()
  }
  await diag.close()
} finally {
  await browser.close()
}
