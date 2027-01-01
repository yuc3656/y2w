// VERIFY_BASE 指定待测前端。使用模拟用户，五套外观截图写到 .verify/assistant。
import assert from 'node:assert/strict'
import { mkdirSync } from 'node:fs'
import { chromium } from 'playwright'

const base = process.env.VERIFY_BASE || 'http://127.0.0.1:3000'
const out = '.verify/assistant'
mkdirSync(out, { recursive: true })

function luminance(rgb) {
  const [r, g, b] = rgb.match(/\d+/g).slice(0, 3).map(n => {
    const x = Number(n) / 255
    return x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4
  })
  return .2126 * r + .7152 * g + .0722 * b
}

const browser = await chromium.launch()
try {
  for (const theme of ['graphite', 'night', 'read', 'eyecare', 'light']) {
    const page = await browser.newPage({ viewport: { width: 1200, height: 800 }, deviceScaleFactor: 2 })
    await page.addInitScript(t => localStorage.setItem('y2w-theme', t), theme)
    const data = {
      '/api/auth/me': { username: 'demo', user_type: 'user', user_no: 1 },
      '/api/user/config': { theme },
      '/api/agent/config': { enabled: true },
      '/api/auth/captcha': { disabled: true },
      '/api/asr/models': [],
    }
    await page.route('**/api/**', route => route.fulfill({
      json: data[new URL(route.request().url()).pathname] ?? { items: [], total: 0 },
    }))
    await page.goto(base, { waitUntil: 'domcontentloaded' })
    const button = page.locator('.agent-ball')
    await button.waitFor()
    assert.equal(await page.locator('html').getAttribute('data-theme'), theme)
    await button.screenshot({ path: out + '/' + theme + '.png' })
    const mark = button.locator('.quill')
    const bounds = await mark.boundingBox()
    assert.ok(bounds.width >= 24 && bounds.height >= 24)
    const { ink, stops } = await mark.evaluate(el => ({
      ink: getComputedStyle(el.querySelector('path')).fill,
      stops: getComputedStyle(el.parentNode).backgroundImage.match(/rgb\([^)]+\)/g),
    }))
    assert.ok(stops?.length >= 2)
    const contrast = (luminance(ink) + .05) / (Math.max(...stops.map(luminance)) + .05)
    console.log(theme, '羽笔最小对比度', contrast.toFixed(2))
    assert.ok(contrast >= 3)
    await button.hover()
    assert.notEqual(await mark.locator('.spark').evaluate(el => getComputedStyle(el).animationName), 'none')
    await button.click()
    await page.locator('.agent-panel').screenshot({ path: out + '/' + theme + '-panel.png' })
    await page.keyboard.press('Escape')
    await button.waitFor()
    await page.close()
  }
} finally {
  await browser.close()
}
