/**
 * 笔记面板「编辑」按钮诊断。
 *
 * 用法（token 与任务号由外部注入）：
 *   $env:VERIFY_TOKEN="<cookie>"; $env:VERIFY_TASK="<task_id>"
 *   $env:VERIFY_BASE="http://127.0.0.1:3001"; $env:VERIFY_COOKIE="y2w_token_8001"
 *   node scripts/inspect-note-edit.mjs
 */
import { mkdirSync } from 'node:fs'
import { chromium } from 'playwright'

const BASE = process.env.VERIFY_BASE || 'http://127.0.0.1:3000'
const TOKEN = process.env.VERIFY_TOKEN || ''
const TASK = process.env.VERIFY_TASK || ''
const COOKIE_NAME = process.env.VERIFY_COOKIE || 'y2w_token_3000'

mkdirSync('.verify', { recursive: true })
const browser = await chromium.launch()
const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
if (TOKEN) await ctx.addCookies([{ name: COOKIE_NAME, value: TOKEN, url: BASE }])
const page = await ctx.newPage()

const logs = []
page.on('pageerror', e => logs.push(`pageerror: ${e.message}`))
page.on('console', m => {
  if (m.type() === 'error' || m.type() === 'warning') logs.push(`${m.type()}: ${m.text().slice(0, 240)}`)
})

await page.goto(`${BASE}/task/${TASK}`, { waitUntil: 'domcontentloaded', timeout: 45000 })
await page.waitForTimeout(2500)

// 切到「笔记」标签页
const noteTab = page.locator('.view-mode-tab', { hasText: '笔记' }).first()
if (await noteTab.count()) {
  await noteTab.click()
  await page.waitForTimeout(1200)
  console.log('已点击「笔记」标签页')
} else {
  console.log('!! 没找到「笔记」标签页，当前标签：', await page.locator('.view-mode-tab').allInnerTexts())
}

const snapshot = async label => {
  const state = await page.evaluate(() => {
    const q = sel => document.querySelector(sel)
    const panel = q('.task-note-panel')
    const read = q('.note-read-state')
    const editor = q('.note-editor-state')
    const btns = panel ? [...panel.querySelectorAll('button')].map(b => b.textContent.trim()).filter(Boolean) : []
    return {
      hasPanel: !!panel,
      panelVisible: panel ? getComputedStyle(panel).display !== 'none' : null,
      readState: !!read,
      editorState: !!editor,
      editorVisible: editor ? getComputedStyle(editor).display !== 'none' : null,
      mdEditor: !!q('.md-editor') || !!q('.note-md-editor'),
      buttons: btns,
      viewMode: (document.querySelector('.view-mode-tab.is-active') || {}).textContent || null,
    }
  })
  console.log(`\n[${label}]`, JSON.stringify(state, null, 2))
  return state
}

await snapshot('切到笔记后')

const editBtn = page.locator('.note-read-state button', { hasText: '编辑' }).first()
const editCount = await editBtn.count()
console.log('\n编辑按钮数量:', editCount)
if (editCount === 0) {
  console.log('!! 阅读态里没有「编辑」按钮（可能 can_edit=false 或不在阅读态）')
} else {
  await editBtn.click()
  await page.waitForTimeout(900)
  const after = await snapshot('点击编辑后')
  console.log('\n编辑态是否出现:', after.editorState)

  // 路径 A：没改动 → 点取消应直接退出（曾经毫无反应）
  await page.locator('.note-editor-state button', { hasText: '取消' }).first().click()
  await page.waitForTimeout(600)
  const clean = await snapshot('无改动点取消后')
  console.log('→ 干净取消是否退出编辑态:', !clean.editorState && clean.readState)

  // 路径 B：改动后 → 点取消应弹确认，确认后退出
  await page.locator('.note-read-state button', { hasText: '编辑' }).first().click()
  await page.waitForTimeout(700)
  // md-editor-v3 用的是 CodeMirror 6（`.cm-content[contenteditable]`），不是 textarea，
  // 所以只能点进去用键盘输入；对 textarea 做 fill 会静默失败、dirty 永远是 false。
  const cm = page.locator('.note-md-editor .cm-content').first()
  if (await cm.count()) {
    await cm.click()
    await page.keyboard.press('Control+End')
    await page.keyboard.type('追加的一行改动')
  } else {
    console.log('!! 没找到 CodeMirror 编辑区，跳过有改动路径')
  }
  await page.waitForTimeout(500)
  await page.locator('.note-editor-state button', { hasText: '取消' }).first().click()
  await page.waitForTimeout(700)
  const dialogVisible = await page.locator('.note-confirm-box').isVisible().catch(() => false)
  console.log('→ 有改动点取消是否弹确认:', dialogVisible)
  if (dialogVisible) {
    await page.locator('.note-confirm-box button', { hasText: '放弃修改' }).first().click()
    await page.waitForTimeout(700)
    const dirty = await snapshot('确认放弃后')
    console.log('→ 确认放弃是否退出编辑态:', !dirty.editorState && dirty.readState)
  }
}

await page.screenshot({ path: '.verify/note-edit.png', fullPage: false })
console.log('\n--- 控制台 ---')
if (!logs.length) console.log('（无异常）')
else logs.slice(0, 15).forEach(l => console.log(' ', l))

await ctx.close()
await browser.close()
