/**
 * 详情页「笔记/优化文本/原始转写/逐句时间轴」tab 组诊断。
 * 重点：滑动高亮块（.view-mode-slider）是否存在、尺寸对不对、点击后是否移动、transition 是否生效。
 */
import { chromium, firefox } from 'playwright'

const BASE = process.env.VERIFY_BASE || 'http://127.0.0.1:3000'
const TOKEN = process.env.VERIFY_TOKEN || ''
const TASK_ID = process.env.VERIFY_TASK || ''
const COOKIE_NAME = process.env.VERIFY_COOKIE || 'y2w_token_3000'
const VP = process.env.VERIFY_VIEWPORT === 'mobile'
  ? { width: 390, height: 844 }
  : { width: 1440, height: 900 }

const ENGINE = process.env.VERIFY_ENGINE === 'firefox' ? firefox : chromium
const browser = await ENGINE.launch()
const ctx = await browser.newContext({ viewport: VP, isMobile: VP.width < 500 })
if (TOKEN) await ctx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
const page = await ctx.newPage()
await page.goto(`${BASE}/task/${TASK_ID}`, { waitUntil: 'domcontentloaded', timeout: 45000 })
await page.waitForTimeout(1500)

const probe = () => page.evaluate(() => {
  const wrap = document.querySelector('.view-mode-tabs')
  const slider = document.querySelector('.view-mode-slider')
  const tabs = Array.from(document.querySelectorAll('.view-mode-tab'))
  const box = el => {
    if (!el) return null
    const r = el.getBoundingClientRect()
    const cs = getComputedStyle(el)
    return {
      x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height),
      left: cs.left, bg: cs.backgroundColor, z: cs.zIndex, opacity: cs.opacity,
    }
  }
  return {
    wrapBox: box(wrap),
    sliderBox: box(slider),
    sliderInlineLeft: slider ? slider.getAttribute('style') : '(无 slider 元素)',
    sliderTransition: slider ? `${getComputedStyle(slider).transitionProperty} ${getComputedStyle(slider).transitionDuration}` : '',
    tabs: tabs.map(t => ({
      text: t.innerText.trim(),
      active: t.classList.contains('active'),
      box: box(t),
    })),
    tabTransition: tabs[0] ? `${getComputedStyle(tabs[0]).transitionProperty} ${getComputedStyle(tabs[0]).transitionDuration}` : '',
    reducedMotion: window.matchMedia('(prefers-reduced-motion: reduce)').matches,
  }
})

console.log('引擎:', process.env.VERIFY_ENGINE || 'chromium')
console.log('视口:', `${VP.width}×${VP.height}`)
const state0 = await probe()
console.log('\n==== 初始 =====')
console.log('  容器:', JSON.stringify(state0.wrapBox))
console.log('  滑块:', JSON.stringify(state0.sliderBox))
console.log('  滑块 inline style:', state0.sliderInlineLeft)
console.log('  滑块 transition:', state0.sliderTransition || '(空)')
console.log('  tab transition:', state0.tabTransition || '(空)')
console.log('  prefers-reduced-motion:', state0.reducedMotion)
console.log('  tabs:')
for (const t of state0.tabs) {
  console.log(`    ${t.active ? '●' : '○'} "${t.text}" x=${t.box.x} w=${t.box.w} h=${t.box.h} bg=${t.box.bg}`)
}

// 逐个点击，看滑块是否跟随
console.log('\n==== 点击各 tab，看滑块 left/位置是否变化 ====')
for (let i = 0; i < state0.tabs.length; i += 1) {
  await page.locator('.view-mode-tab').nth(i).click()
  await page.waitForTimeout(500)
  const s = await probe()
  const sl = s.sliderBox
  console.log(`  点 "${s.tabs[i].text}" -> 滑块 x=${sl ? sl.x : '无'} w=${sl ? sl.w : '-'} inline=${s.sliderInlineLeft}`)
}

// transition 是否真的会动：改 left 观察中途值
const animating = await page.evaluate(async () => {
  const slider = document.querySelector('.view-mode-slider')
  if (!slider) return 'no-slider'
  const before = getComputedStyle(slider).left
  slider.style.left = 'calc(3px + 3 * (100% - 6px) / 4)'
  await new Promise(r => requestAnimationFrame(r))
  const dur = getComputedStyle(slider).transitionDuration
  return { before, dur, transitionProperty: getComputedStyle(slider).transitionProperty }
})
console.log('\n==== transition 生效性 ====', JSON.stringify(animating))

await page.screenshot({ path: `.verify/diag-tabs-${VP.width}.png` })
await browser.close()
