<template>
  <section class="task-note-panel" v-loading="loading || saving || deleting">
    <div v-if="loadError" class="note-empty-state">
      <div class="note-empty-icon">!</div>
      <h3>笔记加载失败</h3>
      <p>{{ loadError }}</p>
      <button class="note-btn" @click="loadNote">重新加载</button>
    </div>

    <template v-else-if="loaded">
      <div v-if="editing" class="note-editor-state">
        <div class="note-toolbar">
          <div class="note-status">
            <span :class="['note-status-dot', { dirty }]" aria-hidden="true"></span>
            {{ dirty ? '有未保存的修改' : '内容已保存' }}
          </div>
          <div class="note-actions">
            <button class="note-btn" @click="triggerImport">导入</button>
            <button class="note-btn note-btn-cancel" @click="cancelEditing">取消</button>
            <button class="note-btn" :disabled="saving || !dirty" @click="saveNote">保存</button>
          </div>
        </div>

        <MdEditor
          ref="mdEditorRef"
          v-model="draft"
          class="note-md-editor"
          language="zh-CN"
          theme="dark"
          preview-theme="default"
          code-theme="atom"
          :sanitize="sanitizeMarkdownHtml"
          :no-upload-img="true"
          :no-katex="true"
          :toolbars-exclude="['image', 'mermaid', 'katex', 'github', 'htmlPreview', 'catalog', 'save']"
          :show-code-row-number="true"
          :show-toolbar-name="true"
          @on-save="saveNote"
        />
        <div class="note-editor-footer">
          <span>Markdown · UTF-8 · 最大 1 MiB</span>
          <span>{{ formatBytes(draftBytes) }} / 1 MiB</span>
        </div>
      </div>

      <div v-else-if="note?.exists" class="note-read-state">
        <div class="note-toolbar">
          <div class="note-status">最后更新：{{ formatTime(note.updated_at) }}</div>
          <div class="note-actions">
            <button class="note-btn" @click="downloadNote">下载</button>
            <template v-if="note.can_edit">
              <button class="note-btn" @click="triggerImport">导入</button>
              <button class="note-btn" @click="startEditing">编辑</button>
              <el-popconfirm
                title="删除后无法恢复，确定删除这篇笔记吗？"
                confirm-button-text="删除"
                cancel-button-text="取消"
                width="260"
                @confirm="removeNote"
              >
                <template #reference>
                  <button class="note-btn note-btn-delete">删除</button>
                </template>
              </el-popconfirm>
            </template>
          </div>
        </div>
        <div class="note-preview-shell">
          <MdPreview
            ref="mdPreviewRef"
            class="note-md-preview"
            :editor-id="notePreviewId"
            :model-value="note.content"
            language="zh-CN"
            theme="dark"
            preview-theme="default"
            code-theme="atom"
            :sanitize="sanitizeMarkdownHtml"
            :show-code-row-number="true"
            :no-katex="true"
          />
        </div>
      </div>

      <div v-else class="note-empty-state">
        <svg viewBox="0 0 24 24" width="42" height="42" fill="none" aria-hidden="true">
          <path d="M6 3h9l3 3v15H6z" fill="rgba(42,219,92,.08)" stroke="#2ADB5C" stroke-width="1.4"/>
          <path d="M15 3v4h4M9 11h6M9 15h5" stroke="#2ADB5C" stroke-width="1.4" stroke-linecap="round" opacity=".65"/>
        </svg>
        <h3>{{ note?.can_edit ? '还没有笔记' : '该任务暂无笔记' }}</h3>
        <p v-if="note?.can_edit">用 Markdown 整理这次转写的重点内容</p>
        <div v-if="note?.can_edit" class="note-empty-actions">
          <button class="note-btn" @click="startEditing">新建笔记</button>
          <button class="note-btn" @click="triggerImport">导入 Markdown</button>
        </div>
      </div>
    </template>

    <input
      ref="fileInput"
      class="note-file-input"
      type="file"
      accept=".md,.markdown,.txt,text/markdown,text/plain"
      @change="handleImport"
    />

    <Teleport to="body">
      <button
        v-if="catalogOpen"
        class="note-catalog-backdrop"
        type="button"
        aria-label="关闭笔记目录"
        @click="closeCatalog"
      ></button>
      <aside v-if="catalogOpen" class="note-catalog-panel" aria-label="笔记目录">
        <header class="note-catalog-header">
          <div>
            <strong>笔记目录</strong>
            <span>点击标题快速定位</span>
          </div>
          <button type="button" title="关闭笔记目录" aria-label="关闭笔记目录" @click="closeCatalog">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6 6 18"/></svg>
          </button>
        </header>
        <div class="note-catalog-content">
          <MdCatalog
            v-if="catalogHasHeadings"
            :editor-id="notePreviewId"
            :scroll-element="catalogScrollElement"
            theme="dark"
            :offset-top="84"
            :scroll-element-offset-top="76"
            :catalog-max-depth="4"
          />
          <div v-else class="note-catalog-empty">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 5h14M5 12h14M5 19h14"/></svg>
            <span>本篇笔记暂无目录</span>
            <small>添加 Markdown 标题后会自动生成</small>
          </div>
        </div>
      </aside>
    </Teleport>
  </section>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import DOMPurify from 'dompurify'
import { MdCatalog, MdEditor, MdPreview, config } from 'md-editor-v3'
import 'md-editor-v3/lib/style.css'
import mermaid from 'mermaid'
import api from '../utils/api.js'

// Mermaid 暗色主题：传入预配置的实例给 md-editor-v3
mermaid.initialize({ theme: 'dark', themeVariables: { fontSize: '14px' } })
config({
  editorExtensions: {
    mermaid: {
      instance: mermaid,
    },
  },
})

const MAX_NOTE_BYTES = 1024 * 1024
// 编辑器 maxlength 按 UTF-16 字符计数；服务端仍以 UTF-8 字节做最终限制。
const props = defineProps({
  taskId: { type: String, required: true },
  libId: { type: [String, Number], default: null },
  active: { type: Boolean, default: false },
})

const note = ref(null)
const draft = ref('')
const loaded = ref(false)
const loading = ref(false)
const saving = ref(false)
const deleting = ref(false)
const editing = ref(false)
const loadError = ref('')
const fileInput = ref(null)
const mdEditorRef = ref(null)
const mdPreviewRef = ref(null)
const catalogOpen = ref(false)
const catalogHasHeadings = ref(false)
const catalogScrollElement = ref(null)
let fullscreenObserver = null
let noteLoadPromise = null

const originalContent = computed(() => note.value?.content ?? '')
const dirty = computed(() => editing.value && (!note.value?.exists || draft.value !== originalContent.value))
const draftBytes = computed(() => new TextEncoder().encode(draft.value).length)
const notePreviewId = computed(() => `task-note-preview-${String(props.taskId).replace(/[^a-zA-Z0-9_-]/g, '-')}`)

function sanitizeMarkdownHtml(html) {
  // 用 DOMParser 提取 mermaid 容器，绕过 DOMPurify 对 SVG 内容的限制
  const mermaidSlots = []
  const doc = new DOMParser().parseFromString(html, 'text/html')
  doc.querySelectorAll('[class*="mermaid"]').forEach((el) => {
    // md-editor-v3 only recognizes a closing ``` fence when deciding whether
    // a Mermaid block is complete. Markdown also allows ~~~ fences, which
    // this note (and generated notes in general) may use. Clear the internal
    // guard so Mermaid can render the already parsed block instead of leaving
    // its source text visible.
    if (el.classList.contains('md-editor-mermaid') && el.getAttribute('data-closed') === 'false') {
      el.removeAttribute('data-closed')
    }
    const idx = mermaidSlots.length
    mermaidSlots.push(el.outerHTML)
    el.replaceWith(`__MERMAID_SLOT_${idx}__`)
  })

  const clean = DOMPurify.sanitize(doc.body.innerHTML, {
    FORBID_TAGS: ['script', 'iframe', 'object', 'embed', 'form'],
    FORBID_ATTR: [/^on/i],
    ADD_TAGS: ['foreignObject'],
    ADD_ATTR: ['style', 'fill', 'stroke', 'transform', 'viewBox', 'xmlns'],
  })

  // 还原 mermaid SVG
  const withMermaid = clean.replace(
    /__MERMAID_SLOT_(\d+)__/g,
    (_match, idx) => mermaidSlots[Number(idx)] ?? '',
  )

  const template = document.createElement('template')
  template.innerHTML = withMermaid
  template.content.querySelectorAll('img').forEach((img) => {
    if (!/^https?:\/\//i.test(img.getAttribute('src') || '')) img.removeAttribute('src')
  })
  template.content.querySelectorAll('a').forEach((link) => {
    const href = link.getAttribute('href') || ''
    if (href && !href.startsWith('#') && !/^https?:\/\//i.test(href)) link.removeAttribute('href')
    link.setAttribute('rel', 'noopener noreferrer')
  })
  return template.innerHTML
}

function noteParams() {
  return props.libId ? { lib_id: props.libId } : {}
}

async function loadNote() {
  if (noteLoadPromise) return noteLoadPromise
  noteLoadPromise = (async () => {
    loading.value = true
    loadError.value = ''
    try {
      note.value = await api.get(`/tasks/${props.taskId}/note`, { params: noteParams() })
      draft.value = note.value.content ?? ''
      loaded.value = true
      editing.value = false
    } catch (error) {
      loadError.value = error.message || '无法加载笔记'
    } finally {
      loading.value = false
    }
  })()
  try {
    return await noteLoadPromise
  } finally {
    noteLoadPromise = null
  }
}

function startEditing() {
  if (!note.value?.can_edit) return
  closeCatalog()
  draft.value = note.value.content ?? ''
  editing.value = true
}

function closeCatalog() {
  catalogOpen.value = false
}

async function refreshCatalogHeadings() {
  await nextTick()
  await new Promise(resolve => requestAnimationFrame(resolve))
  const previewElement = mdPreviewRef.value?.$el
  catalogHasHeadings.value = Boolean(
    previewElement?.querySelector?.('.md-editor-preview h1, .md-editor-preview h2, .md-editor-preview h3, .md-editor-preview h4'),
  )
}

async function openCatalog() {
  if (!loaded.value) await loadNote()
  if (!note.value?.exists || editing.value) return false
  catalogOpen.value = true
  await refreshCatalogHeadings()
  return true
}

async function confirmDiscard() {
  if (!dirty.value) return true
  try {
    await ElMessageBox.confirm('当前笔记有未保存的修改，确定放弃吗？', '未保存的笔记', {
      confirmButtonText: '放弃修改',
      cancelButtonText: '继续编辑',
      showClose: false,
      closeOnClickModal: false,
      lockScroll: false,
      autofocus: false,
      customClass: 'note-confirm-box',
      confirmButtonClass: 'note-confirm-danger',
      cancelButtonClass: 'note-confirm-neutral',
    })
    draft.value = originalContent.value
    editing.value = false
    return true
  } catch {
    return false
  }
}

async function cancelEditing() {
  if (await confirmDiscard()) editing.value = false
}

async function saveNote() {
  if (!note.value?.can_edit || saving.value || !dirty.value) return
  if (draftBytes.value > MAX_NOTE_BYTES) {
    ElMessage.warning('笔记内容不能超过 1 MiB')
    return
  }
  saving.value = true
  try {
    if (note.value.exists) {
      note.value = await api.put(`/tasks/${props.taskId}/note`, {
        content: draft.value,
        version: note.value.version,
      })
    } else {
      note.value = await api.post(`/tasks/${props.taskId}/note`, { content: draft.value })
    }
    draft.value = note.value.content ?? ''
    editing.value = false
    ElMessage.success('笔记已保存')
  } catch (error) {
    if (error.code === 'NOTE_VERSION_CONFLICT') {
      try {
        await ElMessageBox.confirm(error.message, '版本冲突', {
          confirmButtonText: '加载最新内容',
          cancelButtonText: '保留当前草稿',
          showClose: false,
          closeOnClickModal: false,
          lockScroll: false,
          customClass: 'note-confirm-box',
          confirmButtonClass: 'note-confirm-danger',
          cancelButtonClass: 'note-confirm-neutral',
        })
        await loadNote()
      } catch {
        // 用户选择保留当前草稿，继续停留在编辑态。
      }
    } else {
      ElMessage.error(error.message || '保存笔记失败')
    }
  } finally {
    saving.value = false
  }
}

function triggerImport() {
  if (!note.value?.can_edit) return
  fileInput.value?.click()
}

async function handleImport(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  if (!/\.(md|markdown|txt)$/i.test(file.name)) {
    ElMessage.warning('只支持 .md、.markdown 或 .txt 文件')
    return
  }
  if (file.size > MAX_NOTE_BYTES) {
    ElMessage.warning('导入文件不能超过 1 MiB')
    return
  }

  let content
  try {
    content = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer())
  } catch {
    ElMessage.error('文件不是有效的 UTF-8 文本')
    return
  }

  if (draft.value) {
    try {
      await ElMessageBox.confirm('导入将替换当前编辑区内容，确定继续吗？', '导入 Markdown', {
        confirmButtonText: '替换内容',
        cancelButtonText: '取消',
        showClose: false,
        closeOnClickModal: false,
        lockScroll: false,
        customClass: 'note-confirm-box',
        confirmButtonClass: 'note-confirm-danger',
        cancelButtonClass: 'note-confirm-neutral',
      })
    } catch {
      return
    }
  }
  draft.value = content
  editing.value = true
}

async function removeNote() {
  if (!note.value?.exists || !note.value.can_edit) return
  deleting.value = true
  try {
    await api.delete(`/tasks/${props.taskId}/note`, { params: { version: note.value.version } })
    note.value = { exists: false, content: null, version: null, created_at: null, updated_at: null, can_edit: true }
    closeCatalog()
    draft.value = ''
    editing.value = false
    ElMessage.success('笔记已删除')
  } catch (error) {
    if (error.code === 'NOTE_VERSION_CONFLICT') {
      ElMessage.warning(error.message)
      await loadNote()
    } else {
      ElMessage.error(error.message || '删除笔记失败')
    }
  } finally {
    deleting.value = false
  }
}

async function downloadNote() {
  try {
    const params = new URLSearchParams()
    if (props.libId) params.set('lib_id', props.libId)
    const query = params.toString() ? `?${params}` : ''
    const response = await fetch(`/api/tasks/${props.taskId}/note/download${query}`, { credentials: 'same-origin' })
    if (!response.ok) {
      const data = await response.json().catch(() => null)
      const detail = data?.detail
      throw new Error((typeof detail === 'object' ? detail?.message : detail) || '下载笔记失败')
    }
    const blob = await response.blob()
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    const disposition = response.headers.get('Content-Disposition') || ''
    const match = disposition.match(/filename\*=UTF-8''([^;]+)/i)
    anchor.download = match ? decodeURIComponent(match[1]) : '笔记.md'
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  } catch (error) {
    ElMessage.error(error.message || '下载笔记失败')
  }
}

function formatTime(value) {
  return value ? new Date(value).toLocaleString('zh-CN') : '-'
}

function formatBytes(value) {
  if (value < 1024) return `${value} B`
  return `${(value / 1024).toFixed(1)} KiB`
}

function handleBeforeUnload(event) {
  if (!dirty.value) return
  event.preventDefault()
  event.returnValue = ''
}

function clearFullscreenObserver() {
  fullscreenObserver?.disconnect()
  fullscreenObserver = null
  document.body.classList.remove('note-editor-is-fullscreen')
}

async function observeEditorFullscreen() {
  clearFullscreenObserver()
  await nextTick()
  const editorElement = mdEditorRef.value?.$el
  if (!(editorElement instanceof HTMLElement)) return

  const syncFullscreenClass = () => {
    document.body.classList.toggle(
      'note-editor-is-fullscreen',
      editorElement.classList.contains('md-editor-fullscreen'),
    )
  }
  fullscreenObserver = new MutationObserver(syncFullscreenClass)
  fullscreenObserver.observe(editorElement, { attributes: true, attributeFilter: ['class'] })
  syncFullscreenClass()
}

watch(() => props.active, (active) => {
  if (active && !loaded.value && !loading.value) loadNote()
  if (!active) closeCatalog()
}, { immediate: true })

watch(editing, (isEditing) => {
  if (isEditing) observeEditorFullscreen()
  else clearFullscreenObserver()
})

watch(() => note.value?.content, refreshCatalogHeadings, { flush: 'post' })

function handleCatalogKeydown(event) {
  if (event.key === 'Escape') closeCatalog()
}

onBeforeRouteLeave(async () => await confirmDiscard())
window.addEventListener('beforeunload', handleBeforeUnload)
window.addEventListener('keydown', handleCatalogKeydown)
catalogScrollElement.value = document.documentElement
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', handleBeforeUnload)
  window.removeEventListener('keydown', handleCatalogKeydown)
  clearFullscreenObserver()
})

defineExpose({ confirmDiscard, openCatalog, closeCatalog })
</script>

<style scoped>
.task-note-panel {
  min-height: 220px;
}

.note-catalog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 69;
  padding: 0;
  border: 0;
  background: transparent;
  cursor: default;
}

.note-catalog-panel {
  position: fixed;
  z-index: 70;
  top: 50%;
  left: 54px;
  width: min(270px, calc(100vw - 72px));
  max-height: min(72vh, 640px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border: 1px solid rgba(42,219,92,.18);
  border-radius: 13px;
  color: var(--y2w-text);
  background: rgba(24,24,24,.88);
  box-shadow: 0 16px 42px rgba(0,0,0,.38), inset 0 1px 0 rgba(255,255,255,.05);
  backdrop-filter: blur(20px);
  transform: translateY(-50%);
}

.note-catalog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 13px;
  border-bottom: 1px solid rgba(255,255,255,.07);
}

.note-catalog-header > div {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.note-catalog-header strong {
  color: var(--y2w-text-h);
  font-size: 13px;
}

.note-catalog-header span {
  margin-top: 2px;
  color: var(--y2w-text-muted);
  font-size: 10px;
}

.note-catalog-header button {
  width: 27px;
  height: 27px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  padding: 0;
  border: 1px solid rgba(255,255,255,.08);
  border-radius: 7px;
  color: var(--y2w-text-muted);
  background: rgba(255,255,255,.03);
  cursor: pointer;
}

.note-catalog-header button:hover {
  color: var(--y2w-green);
  border-color: rgba(42,219,92,.25);
}

.note-catalog-header svg,
.note-catalog-empty svg {
  width: 15px;
  height: 15px;
  fill: none;
  stroke: currentColor;
  stroke-width: 2;
  stroke-linecap: round;
}

.note-catalog-content {
  min-height: 140px;
  overflow-y: auto;
  padding: 9px 8px 12px;
  scrollbar-width: thin;
  scrollbar-color: rgba(255,255,255,.16) transparent;
}

.note-catalog-content::-webkit-scrollbar { width: 6px; }
.note-catalog-content::-webkit-scrollbar-track { background: transparent; }
.note-catalog-content::-webkit-scrollbar-thumb {
  border: 1px solid transparent;
  border-radius: 6px;
  background: rgba(255,255,255,.16);
  background-clip: padding-box;
}

.note-catalog-content :deep(.md-editor-catalog) {
  --md-color: #aaa;
  --md-bk-color: transparent;
  font: 400 12px var(--y2w-font);
}

.note-catalog-content :deep(.md-editor-catalog-indicator) {
  width: 3px;
  background: var(--y2w-green);
}

.note-catalog-content :deep(.md-editor-catalog-active > span),
.note-catalog-content :deep(.md-editor-catalog-link span:hover) {
  color: var(--y2w-green-light);
}

.note-catalog-empty {
  min-height: 120px;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 7px;
  color: var(--y2w-text-muted);
  text-align: center;
}

.note-catalog-empty svg { width: 22px; height: 22px; opacity: .65; }
.note-catalog-empty span { color: var(--y2w-text); font-size: 12px; }
.note-catalog-empty small { color: #6f6f6f; font-size: 10px; }

@media (max-width: 900px) {
  .note-catalog-backdrop { background: rgba(0,0,0,.52); }
  .note-catalog-panel {
    top: 0;
    bottom: 0;
    left: 0;
    width: min(86vw, 340px);
    max-height: none;
    border-radius: 0 14px 14px 0;
    background: rgba(24,24,24,.96);
    transform: none;
  }
}

.note-toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.note-status {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: var(--y2w-text-muted);
  font-size: 12px;
}

.note-status-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: rgba(255,255,255,.22);
}

.note-status-dot.dirty {
  background: var(--y2w-green);
  box-shadow: 0 0 8px rgba(42,219,92,.3);
}

.note-actions,
.note-empty-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}

.note-btn {
  min-height: 30px;
  padding: 4px 12px;
  border: 1px solid rgba(255,255,255,.10);
  border-radius: var(--y2w-r-sm);
  color: #d9d9d6;
  background: rgba(255,255,255,.06);
  box-shadow: inset 0 1px 0 rgba(255,255,255,.10), inset 0 -1px 0 rgba(255,255,255,.04), inset 1px 0 0 rgba(255,255,255,.04), inset -1px 0 0 rgba(255,255,255,.04), 0 1px 3px rgba(0,0,0,.15);
  font: 500 12px var(--y2w-font);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}

.note-btn:hover:not(:disabled) {
  color: #fff;
  background: rgba(255,255,255,.09);
  border-color: rgba(255,255,255,.15);
}

.note-btn-delete:hover:not(:disabled) {
  background: rgba(245,108,108,.10);
  border-color: rgba(255,255,255,.10);
  color: #fff;
  box-shadow: inset 0 1px 0 rgba(245,108,108,.08), inset 0 -1px 0 rgba(255,255,255,.04), inset 1px 0 0 rgba(255,255,255,.04), inset -1px 0 0 rgba(255,255,255,.04), 0 1px 3px rgba(0,0,0,.15);
}

.note-btn-cancel:hover:not(:disabled) {
  background: rgba(245,108,108,.10);
  border-color: rgba(255,255,255,.10);
  color: #fff;
  box-shadow: inset 0 1px 0 rgba(245,108,108,.08), 0 1px 3px rgba(0,0,0,.15);
}

.note-btn:disabled {
  opacity: .5;
  cursor: not-allowed;
}

.note-empty-state {
  min-height: 240px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 30px 16px;
  text-align: center;
  border: 1px solid rgba(255,255,255,.06);
  border-radius: var(--y2w-r-md);
  background: rgba(30,30,30,.08);
  box-shadow: 0 2px 12px rgba(0,0,0,.1), inset 0 1px 0 rgba(255,255,255,.04);
}

.note-empty-state h3 {
  margin: 2px 0 0;
  color: var(--y2w-text-h);
  font-size: 15px;
}

.note-empty-state p {
  margin: 0 0 4px;
  color: var(--y2w-text-muted);
  font-size: 13px;
}

.note-empty-icon {
  width: 38px;
  height: 38px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  color: var(--y2w-text-muted);
  border: 1px solid rgba(255,255,255,.1);
}

.note-preview-shell,
.note-md-editor {
  overflow: hidden;
  border: 1px solid rgba(255,255,255,.06) !important;
  border-radius: var(--y2w-r-md) !important;
  background: rgba(30,30,30,.08) !important;
  box-shadow: 0 2px 12px rgba(0,0,0,.1), inset 0 1px 0 rgba(255,255,255,.04);
}

.note-md-editor {
  height: 560px;
  --md-bk-color: rgba(30,30,30,.08);
  --md-border-color: rgba(255,255,255,.06);
  --md-color: var(--y2w-text);
  --md-hover-color: rgba(255,255,255,.08);
}

/* MdPreview 的 dark 主题默认把 --md-bk-color 设为 #000。
   阅读态直接覆盖变量，避免 iOS WebKit 的独立绘制层重新露出纯黑背景。 */
.note-md-preview {
  --md-bk-color: transparent !important;
  background-color: transparent !important;
}

/* 页面全屏和浏览器原生全屏都必须脱离普通卡片固定高度。 */
.note-md-editor.md-editor-fullscreen,
.note-md-editor:fullscreen {
  width: 100vw !important;
  height: 100dvh !important;
  max-width: none !important;
  max-height: none !important;
  border: 0 !important;
  border-radius: 0 !important;
  background: rgba(10,10,10,.93) !important;
  --md-bk-color: rgba(10,10,10,.93);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  z-index: 10000 !important;
}

.note-preview-shell :deep(.md-editor),
.note-preview-shell :deep(.md-editor-preview-wrapper),
.note-preview-shell :deep(.md-editor-preview) {
  background: transparent !important;
}

.note-preview-shell :deep(.md-editor-preview-wrapper) {
  padding: 20px 24px !important;
  min-height: 220px;
}

.note-preview-shell :deep(.md-editor-preview) {
  color: var(--y2w-text) !important;
}

/* md-editor-v3 默认把代码块工具栏设为 sticky + z-index: 10000。
   页面级滚动时它会脱离代码块并覆盖文档目录、笔记目录等浮层；
   阅读态不需要工具栏吸顶，将其约束回代码块自身的正常布局。 */
.note-preview-shell :deep(.md-editor-preview .md-editor-code .md-editor-code-head) {
  position: relative !important;
  top: auto !important;
  z-index: 1 !important;
}

/* Mermaid 图表：限制最大宽度防溢出，超出可横向滚动 */
.note-preview-shell :deep(.md-editor-preview .mermaid) {
  max-width: 100%;
  overflow-x: auto;
}

.note-preview-shell :deep(.md-editor-preview .mermaid svg) {
  max-width: 100%;
  height: auto;
}

/* Mermaid flowchart 用 foreignObject 内 HTML div 渲染文字，
   DOMPurify 会剥离非 SVG 元素的内联 style，导致文字颜色丢失，用 CSS 补救 */
.note-preview-shell :deep(.mermaid foreignObject body),
.note-preview-shell :deep(.mermaid foreignObject div),
.note-preview-shell :deep(.mermaid foreignObject span),
.note-preview-shell :deep(.mermaid foreignObject p) {
  color: #e8e8e8 !important;
}

/* 编辑器内预览面板 mermaid foreignObject 文字颜色 */
.note-md-editor :deep(.mermaid foreignObject),
.note-md-editor :deep(.mermaid foreignObject body),
.note-md-editor :deep(.mermaid foreignObject div),
.note-md-editor :deep(.mermaid foreignObject span),
.note-md-editor :deep(.mermaid foreignObject p) {
  color: #e8e8e8 !important;
}

.note-md-editor :deep(.md-editor-toolbar-wrapper) {
  background: rgba(255,255,255,.03) !important;
  border-bottom-color: rgba(255,255,255,.06) !important;
}

.note-md-editor :deep(.cm-editor),
.note-md-editor :deep(.md-editor-input-wrapper),
.note-md-editor :deep(.md-editor-preview-wrapper) {
  background: transparent !important;
}

.note-editor-footer {
  display: flex;
  justify-content: space-between;
  gap: 10px;
  padding: 7px 4px 0;
  color: var(--y2w-text-muted);
  font: 400 11px var(--y2w-font-mono);
}

.note-file-input {
  display: none;
}

@media (max-width: 768px) {
  .note-toolbar {
    align-items: flex-start;
    flex-direction: column;
  }
  .note-actions {
    width: 100%;
  }
  .note-md-editor {
    height: 60vh;
    min-height: 420px;
  }
  .note-md-editor :deep(.md-editor-toolbar) {
    flex-wrap: nowrap;
    overflow-x: auto;
  }
  .note-preview-shell :deep(.md-editor-preview-wrapper) {
    padding: 16px !important;
  }
}
</style>

<!-- 非 scoped：Mermaid foreignObject 文字颜色，编辑器和预览都需要 -->
<style>
foreignObject,
foreignObject body,
foreignObject div,
foreignObject span,
foreignObject p {
  color: #e8e8e8 !important;
}
/* 编辑器内预览面板的 mermaid 文字颜色 */
.md-editor-dark foreignObject,
.md-editor-dark foreignObject body,
.md-editor-dark foreignObject div,
.md-editor-dark foreignObject span,
.md-editor-dark foreignObject p {
  color: #e8e8e8 !important;
}
</style>
