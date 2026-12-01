/**
 * 任务详情页 UI 诊断（临时排查用）
 *
 * 输出：加载失败的资源、控制台错误、样式表状态、按钮的计算样式。
 * 用来判断"按钮 UI 坏掉"到底是 CSS 没加载、样式没命中，还是被别的东西盖住。
 */
import { chromium } from 'playwright'

const BASE = process.env.VERIFY_BASE || 'http://127.0.0.1:3000'
const TOKEN = process.env.VERIFY_TOKEN || ''
const TASK_ID = process.env.VERIFY_TASK || ''
const COOKIE_NAME = process.env.VERIFY_COOKIE || 'y2w_token_3000'
const VIEWPORT = process.env.VERIFY_VIEWPORT === 'mobile'
  ? { width: 390, height: 844 }
  : { width: 1440, height: 900 }

const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: VIEWPORT, isMobile: VIEWPORT.width < 500 })
if (TOKEN) await ctx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
const page = await ctx.newPage()

const failed = []
const errors = []
page.on('requestfailed', r => failed.push(`${r.failure()?.errorText} ${r.url()}`))
page.on('response', r => {
  if (r.status() >= 400) failed.push(`HTTP ${r.status()} ${r.url()}`)
})
page.on('pageerror', e => errors.push(`pageerror: ${e.message}`))
page.on('console', m => {
  if (m.type() === 'error') errors.push(`console.error: ${m.text().slice(0, 160)}`)
})

await page.goto(`${BASE}/task/${TASK_ID}`, { waitUntil: 'domcontentloaded', timeout: 45000 })
await page.waitForTimeout(2500)

console.log('视口:', `${VIEWPORT.width}×${VIEWPORT.height}`)
console.log('\n==== 加载失败的资源 ====')
console.log(failed.length ? failed.join('\n') : '  无')

console.log('\n==== 控制台错误 ====')
console.log(errors.length ? errors.join('\n') : '  无')

const sheetInfo = await page.evaluate(() => {
  return Array.from(document.styleSheets).map(s => {
    let rules = -1
    try { rules = s.cssRules ? s.cssRules.length : -1 } catch (_) { rules = -2 }
    return { href: (s.href || '(inline)').split('/').pop(), rules }
  })
})
console.log('\n==== 样式表状态 ====')
for (const s of sheetInfo) {
  const flag = s.rules === 0 ? '  ← 空表（可能解析失败）' : ''
  console.log(`  ${String(s.rules).padStart(4)} 条规则  ${s.href}${flag}`)
}

const buttons = await page.evaluate(() => {
  return Array.from(document.querySelectorAll('button')).map(el => {
    const cs = getComputedStyle(el)
    const r = el.getBoundingClientRect()
    return {
      text: (el.innerText || el.getAttribute('title') || '').trim().slice(0, 14),
      cls: el.className.toString().slice(0, 60),
      bg: cs.backgroundColor,
      border: cs.borderTopWidth + ' ' + cs.borderTopStyle + ' ' + cs.borderTopColor,
      radius: cs.borderRadius,
      color: cs.color,
      size: `${Math.round(r.width)}×${Math.round(r.height)}`,
      visible: r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none',
      z: cs.zIndex,
    }
  })
})

console.log(`\n==== 页面按钮（共 ${buttons.length} 个）====`)
for (const b of buttons) {
  // 透明背景 + 0 边框 + 0 圆角 = 典型的"样式没命中"
  const unstyled = (b.bg === 'rgba(0, 0, 0, 0)' || b.bg === 'transparent')
    && b.border.startsWith('0')
    && (b.radius === '0px')
  const mark = unstyled && b.visible ? '  ⚠ 疑似无样式' : ''
  console.log(`  ${b.visible ? ' ' : '✕'} [${b.size}] "${b.text}" bg=${b.bg} border=${b.border} r=${b.radius}${mark}`)
  if (b.cls) console.log(`        class="${b.cls}"`)
}

// 悬浮控件与按钮是否重叠
const overlay = await page.evaluate(() => {
  const pick = sel => {
    const el = document.querySelector(sel)
    if (!el) return null
    const r = el.getBoundingClientRect()
    if (!r.width || !r.height) return null
    return { sel, x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }
  }
  return ['.agent-ball', '.reader-quick-rail', '.agent-panel']
    .map(pick).filter(Boolean)
})
console.log('\n==== 悬浮控件位置 ====')
for (const o of overlay) console.log(`  ${o.sel}  (${o.x},${o.y}) ${o.w}×${o.h}`)

if (overlay.length) {
  const hits = await page.evaluate((boxes) => {
    const out = []
    const btns = Array.from(document.querySelectorAll('button'))
    for (const b of boxes) {
      const box = document.querySelector(b.sel).getBoundingClientRect()
      for (const btn of btns) {
        if (btn.closest(b.sel)) continue
        const r = btn.getBoundingClientRect()
        if (!r.width || !r.height) continue
        const overlap = !(box.right < r.left || r.right < box.left || box.bottom < r.top || r.bottom < box.top)
        if (overlap) {
          out.push(`${b.sel} 盖住了按钮 "${(btn.innerText || '').trim().slice(0, 16)}"`)
        }
      }
    }
    return out
  }, overlay)
  console.log('\n==== 遮挡检查 ====')
  console.log(hits.length ? hits.join('\n') : '  无遮挡')
}


// 文字溢出 / 图标缺失 / 重叠
const health = await page.evaluate(() => {
  const out = { clipped: [], noIcon: 0, iconBtns: 0, tiny: [] }
  for (const el of document.querySelectorAll('button')) {
    const r = el.getBoundingClientRect()
    if (!r.width || !r.height) continue
    if (el.scrollWidth > el.clientWidth + 2) {
      out.clipped.push(`"${(el.innerText || '').trim().slice(0, 14)}" ${el.clientWidth}<${el.scrollWidth}px`)
    }
    if (el.querySelector('svg, i.el-icon')) out.iconBtns += 1
    if (r.height < 18 && (el.innerText || '').trim()) {
      out.tiny.push(`"${el.innerText.trim().slice(0, 12)}" h=${Math.round(r.height)}`)
    }
  }
  return out
})
console.log('\n==== 文字溢出（按钮内文字被裁）====')
console.log(health.clipped.length ? health.clipped.join('\n') : '  无')
console.log(`\n==== 带图标按钮 ${health.iconBtns} 个 ====`)
console.log('\n==== 过矮按钮（h<18 但有文字）====')
console.log(health.tiny.length ? health.tiny.join('\n') : '  无')


// 图标尺寸与字体
const iconHealth = await page.evaluate(() => {
  const out = []
  for (const el of document.querySelectorAll('button')) {
    const r = el.getBoundingClientRect()
    if (!r.width || !r.height) continue
    for (const svg of el.querySelectorAll('svg')) {
      const sr = svg.getBoundingClientRect()
      const bad = sr.width > 40 || sr.height > 40 || sr.width === 0 || sr.height === 0
      out.push({
        btn: (el.innerText || el.title || '').trim().slice(0, 12),
        w: Math.round(sr.width), h: Math.round(sr.height), bad,
        btnBox: `${Math.round(r.width)}×${Math.round(r.height)}`,
      })
    }
  }
  const sample = document.querySelector('.view-mode-tab')
  return {
    icons: out,
    fontFamily: sample ? getComputedStyle(sample).fontFamily.slice(0, 60) : '',
    bodyFontVar: getComputedStyle(document.documentElement).getPropertyValue('--y2w-font').trim().slice(0, 60),
    theme: document.documentElement.getAttribute('data-theme'),
  }
})
console.log('\n==== 当前主题 ====', iconHealth.theme, ' ====')
console.log('==== 字体 =====')
console.log('  --y2w-font =', JSON.stringify(iconHealth.bodyFontVar))
console.log('  按钮 font-family =', iconHealth.fontFamily)
console.log('\n==== 按钮内图标尺寸 ====')
const bad = iconHealth.icons.filter(i => i.bad)
console.log(`  共 ${iconHealth.icons.length} 个图标，异常 ${bad.length} 个`)
for (const i of iconHealth.icons.slice(0, 20)) {
  console.log(`  ${i.bad ? '⚠' : ' '} "${i.btn}" 图标 ${i.w}×${i.h}  按钮 ${i.btnBox}`)
}


// 逐主题检查按钮底色是否有值（缺 token 会退化成透明 = 看起来"坏了"）
const themes = ['night', 'graphite', 'read', 'eyecare', 'light']
const themeReport = []
for (const t of themes) {
  const row = await page.evaluate((theme) => {
    document.documentElement.setAttribute('data-theme', theme)
    const pick = sel => {
      const el = document.querySelector(sel)
      if (!el) return null
      const cs = getComputedStyle(el)
      return { bg: cs.backgroundColor, color: cs.color, border: cs.borderTopColor }
    }
    return {
      theme,
      exportBtn: pick('.export-btn'),
      textAct: pick('.text-act-btn'),
      tab: pick('.view-mode-tab.active'),
      card: pick('.result-card, .content-card, .view-card'),
      textToken: getComputedStyle(document.documentElement).getPropertyValue('--y2w-text').trim(),
    }
  }, t)
  themeReport.push(row)
}
console.log('\n==== 5 套主题下的按钮底色 ====')
for (const r of themeReport) {
  const f = o => o ? `${o.bg} / text ${o.color}` : '(无)'
  console.log(`  ${r.theme.padEnd(9)} export: ${f(r.exportBtn)}`)
  console.log(`  ${''.padEnd(9)} textAct: ${f(r.textAct)}`)
}
const broken = themeReport.filter(r => r.exportBtn && /rgba\(0, 0, 0, 0\)|transparent/.test(r.exportBtn.bg))
console.log(`\n  透明底（疑似缺 token）的主题: ${broken.length ? broken.map(b => b.theme).join(', ') : '无'}`)

await page.screenshot({ path: `.verify/diag-task-${VIEWPORT.width}.png`, fullPage: true })
await browser.close()
