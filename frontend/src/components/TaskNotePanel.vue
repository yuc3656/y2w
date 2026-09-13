<template>
  <section class="task-note-panel" v-loading="loading || saving || deleting">
    <div v-if="loadError" class="note-empty-state">
      <div class="note-empty-icon">!</div>
      <h3>笔记加载失败</h3>
      <p>{{ loadError }}</p>
      <button class="note-btn" @click="loadNotes">重新加载</button>
    </div>

    <template v-else-if="loaded">
      <!-- 多笔记 Tab 栏 -->
      <div v-if="notes.length > 0" class="note-tabs-bar">
        <draggable
          v-model="notes"
          item-key="note_id"
          handle=".note-tab-drag-handle"
          ghost-class="note-tab-ghost"
          animation="150"
          @end="onDragEnd"
        >
          <template #item="{ element }">
            <div
              :class="['note-tab', { active: activeNoteId === element.note_id }]"
              :title="getNoteFullLabel(element)"
              @click="switchNote(element.note_id)"
              @contextmenu.prevent
            >
              <span class="note-tab-drag-handle" title="拖拽排序">⠿</span>
              <span class="note-tab-label">{{ getNoteLabel(element) }}</span>
              <span v-if="editingNoteId === element.note_id" class="note-tab-dirty-dot" title="编辑中"></span>
            </div>
          </template>
        </draggable>
        <el-tooltip
          v-if="canCreate && notes.length < maxNotes"
          content="新建笔记"
          placement="top"
          :show-after="400"
        >
          <button class="note-tab-add" @click="createBlankNote">+</button>
        </el-tooltip>
        <el-tooltip
          v-else-if="canCreate && notes.length >= maxNotes"
          :content="`最多 ${maxNotes} 篇笔记`"
          placement="top"
          :show-after="400"
        >
          <button class="note-tab-add note-tab-add-disabled" disabled>+</button>
        </el-tooltip>
      </div>

      <!-- 笔记内容区 -->
      <template v-if="activeNote || creatingNew">
        <!-- 编辑态 -->
        <div v-if="isEditing" class="note-editor-state">
          <div class="note-toolbar">
            <div class="note-status">
              <span :class="['note-status-dot', { dirty }]" aria-hidden="true"></span>
              {{ dirty ? '有未保存的修改' : '内容已保存' }}
            </div>
            <div class="note-actions">
              <button class="note-btn" @click="triggerImport">导入</button>
              <button class="note-btn note-btn-cancel" @click="cancelEditing">取消</button>
              <button class="note-btn" :disabled="saving || !dirty" @click="saveActiveNote">保存</button>
            </div>
          </div>

          <MdEditor
            ref="mdEditorRef"
            v-model="draft"
            class="note-md-editor"
            language="zh-CN"
            :theme="mdTheme"
            preview-theme="default"
            code-theme="atom"
            :sanitize="sanitizeMarkdownHtml"
            :no-upload-img="true"
            :no-katex="true"
            :toolbars-exclude="['image', 'mermaid', 'katex', 'github', 'htmlPreview', 'catalog', 'save']"
            :show-code-row-number="true"
            :show-toolbar-name="true"
            @on-save="saveActiveNote"
          />
          <div class="note-editor-footer">
            <span>Markdown · UTF-8 · 最大 1 MiB</span>
            <span>{{ formatBytes(draftBytes) }} / 1 MiB</span>
          </div>
        </div>

        <!-- 阅读态 -->
        <div v-else class="note-read-state">
          <div class="note-toolbar">
            <div class="note-status">最后更新：{{ formatTime(activeNote.updated_at) }}</div>
            <div class="note-actions">
              <button class="note-btn" @click="downloadActiveNote">下载</button>
              <template v-if="activeNote.can_edit">
                <button class="note-btn" @click="triggerImport">导入</button>
                <button class="note-btn" @click="startEditing">编辑</button>
                <el-popconfirm
                  title="删除后无法恢复，确定删除这篇笔记吗？"
                  confirm-button-text="删除"
                  cancel-button-text="取消"
                  width="260"
                  @confirm="removeActiveNote"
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
              :model-value="activeNote.content"
              language="zh-CN"
              :theme="mdTheme"
              preview-theme="default"
              code-theme="atom"
              :sanitize="sanitizeMarkdownHtml"
              :show-code-row-number="true"
              :no-katex="true"
            />
          </div>
        </div>
      </template>

      <!-- 无笔记空状态 -->
      <div v-else class="note-empty-state">
        <svg viewBox="0 0 24 24" width="42" height="42" fill="none" aria-hidden="true">
          <path d="M6 3h9l3 3v15H6z" style="fill: var(--y2w-green-surface-soft); stroke: var(--y2w-green)" stroke-width="1.4" />
          <path d="M15 3v4h4M9 11h6M9 15h5" style="stroke: var(--y2w-green)" stroke-width="1.4" stroke-linecap="round" opacity=".65"/>
        </svg>
        <h3>{{ canCreate ? '还没有笔记' : '该任务暂无笔记' }}</h3>
        <p v-if="canCreate">用 Markdown 整理这次转写的重点内容</p>
        <div v-if="canCreate" class="note-empty-actions">
          <button class="note-btn" @click="createBlankNote">新建笔记</button>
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
            :theme="mdTheme"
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
import { ElMessage, ElMessageBox, ElTooltip } from 'element-plus'
import DOMPurify from 'dompurify'
import { MdCatalog, MdEditor, MdPreview, config } from 'md-editor-v3'
import 'md-editor-v3/lib/style.css'
import mermaid from 'mermaid'
import draggable from 'vuedraggable'
import api from '../utils/api.js'
import { isDarkTheme } from '../utils/theme.js'

/* ---------------- Mermaid ----------------
   取色一律从当前主题的令牌读，不用 mermaid 自带的 'default'/'dark' 调色板 ——
   后者是它自己的配色，跟我们的五套主题都对不上。
   只有 theme:'base' 会完整采纳下面这组 themeVariables。

   为什么用 config({ mermaidConfig }) 而不是自己调 mermaid.initialize 了事：
   md-editor-v3 在 theme prop 变化时会**用它自己写死的配置覆盖**我们的 ——
   dark 分支只给 { theme:'dark' }（连 fontSize 都没有），light 分支给一套写死的
   白灰变量。而 theme prop 翻转恰恰是唯一能让已渲染的图重画的途径（它内部会先清
   mermaid 缓存再重新 initialize），所以那个覆盖点必须接管。mermaidConfig 就是
   库为此留的钩子，默认是恒等函数。 */
function mermaidVars() {
  const cs = getComputedStyle(document.documentElement)
  const v = (n) => cs.getPropertyValue(n).trim()
  const text = v('--y2w-text')
  return {
    fontSize: '14px',
    background: v('--y2w-bg-card'),
    primaryColor: v('--y2w-bg-elevated'),
    primaryTextColor: text,
    primaryBorderColor: v('--y2w-border-light'),
    secondaryColor: v('--y2w-bg-hover'),
    secondaryTextColor: text,
    secondaryBorderColor: v('--y2w-border'),
    tertiaryColor: v('--y2w-bg-input'),
    tertiaryTextColor: text,
    tertiaryBorderColor: v('--y2w-border'),
    lineColor: v('--y2w-border-light'),
    textColor: text,
    titleColor: v('--y2w-text-h'),
    mainBkg: v('--y2w-bg-elevated'),
    nodeBorder: v('--y2w-border-light'),
    nodeTextColor: text,
    clusterBkg: v('--y2w-bg-elevated'),
    clusterBorder: v('--y2w-border'),
    edgeLabelBackground: v('--y2w-bg-card'),
    // 时序图
    actorBkg: v('--y2w-bg-elevated'),
    actorBorder: v('--y2w-border-light'),
    actorTextColor: text,
    actorLineColor: v('--y2w-border-light'),
    signalColor: v('--y2w-border-light'),
    signalTextColor: text,
    labelBoxBkgColor: v('--y2w-bg-elevated'),
    labelBoxBorderColor: v('--y2w-border-light'),
    labelTextColor: text,
    loopTextColor: text,
    noteBkgColor: v('--y2w-bg-hover'),
    noteBorderColor: v('--y2w-border-light'),
    noteTextColor: text,
    // 状态图 / 类图
    altBackground: v('--y2w-bg-hover'),
    // 饼图 / 象限图等，用品牌色打头
    pie1: v('--y2w-green'),
    pie2: v('--y2w-green-bright'),
    pie3: v('--y2w-border-light'),
    pie4: v('--y2w-warning'),
    // 用对比色画"当前/激活"节点，比全部同色可读
    activeTaskBkgColor: v('--y2w-bg-hover'),
    activeTaskBorderColor: v('--y2w-green-border'),
    doneTaskBkgColor: v('--y2w-bg-elevated'),
    doneTaskBorderColor: v('--y2w-border'),
  }
}

const MERMAID_MERGE = (cfg) => ({
  ...cfg,                                    // 保留库给的 startOnLoad 等
  theme: 'base',
  themeVariables: { ...cfg.themeVariables, ...mermaidVars() },
})

mermaid.initialize(MERMAID_MERGE({ startOnLoad: false }))
config({
  editorExtensions: {
    mermaid: { instance: mermaid },
  },
  mermaidConfig: MERMAID_MERGE,
})

const MAX_NOTE_BYTES = 1024 * 1024

const props = defineProps({
  taskId: { type: String, required: true },
  libId: { type: [String, Number], default: null },
  active: { type: Boolean, default: false },
})

/* md-editor-v3 只认 'dark' | 'light' 两档。它决定的不只是编辑器自身的配色，
   还决定语法高亮加载哪一份样式表（atom-one-dark / atom-one-light）——
   那份 CSS 是从 CDN 运行时注入的，令牌覆盖不到，只能靠这个 prop 选对。
   注意：prop 翻转同时是库清空 mermaid 缓存、重画图的唯一触发点（见上方注释）。 */
const mdTheme = computed(() => (isDarkTheme() ? 'dark' : 'light'))

// --- 多笔记状态 ---
const notes = ref([])
const activeNoteId = ref(null)
const maxNotes = ref(5)
const canCreate = ref(false)
const loaded = ref(false)
const loading = ref(false)
const loadError = ref('')
let noteLoadPromise = null

// --- 编辑状态 ---
const editingNoteId = ref(null)
const creatingNew = ref(false)  // 是否正在创建新笔记（尚未保存到后端）
const draft = ref('')
const saving = ref(false)
const deleting = ref(false)
const fileInput = ref(null)
const mdEditorRef = ref(null)
const mdPreviewRef = ref(null)
const catalogOpen = ref(false)
const catalogHasHeadings = ref(false)
const catalogScrollElement = ref(null)
let fullscreenObserver = null

// --- 计算属性 ---
const activeNote = computed(() => notes.value.find(n => n.note_id === activeNoteId.value) || null)
const isEditing = computed(() => editingNoteId.value === activeNoteId.value)
const originalContent = computed(() => activeNote.value?.content ?? '')
const dirty = computed(() => isEditing.value && (creatingNew.value ? draft.value !== '' : draft.value !== originalContent.value))
const draftBytes = computed(() => new TextEncoder().encode(draft.value).length)
const notePreviewId = computed(() => `task-note-preview-${String(props.taskId).replace(/[^a-zA-Z0-9_-]/g, '-')}`)

// --- 工具函数 ---
function getNoteLabel(note) {
  if (!note?.content) return '空白笔记'
  const firstLine = note.content.split('\n').find(line => line.trim()) || ''
  const text = firstLine.replace(/^#+\s*/, '').replace(/[*_~`>]/g, '').trim()
  return text.length > 20 ? text.slice(0, 20) + '…' : text || '空白笔记'
}

function getNoteFullLabel(note) {
  if (!note?.content) return '空白笔记'
  const firstLine = note.content.split('\n').find(line => line.trim()) || ''
  const text = firstLine.replace(/^#+\s*/, '').replace(/[*_~`>]/g, '').trim()
  return text || '空白笔记'
}

function noteParams() {
  return props.libId ? { lib_id: props.libId } : {}
}

function sanitizeMarkdownHtml(html) {
  const mermaidSlots = []
  const doc = new DOMParser().parseFromString(html, 'text/html')
  doc.querySelectorAll('[class*="mermaid"]').forEach((el) => {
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

// --- 加载笔记列表 ---
async function loadNotes() {
  if (noteLoadPromise) return noteLoadPromise
  noteLoadPromise = (async () => {
    loading.value = true
    loadError.value = ''
    try {
      const data = await api.get(`/tasks/${props.taskId}/note`, { params: noteParams() })
      notes.value = data.notes || []
      maxNotes.value = data.max_notes || 5
      canCreate.value = data.can_create || false
      loaded.value = true
      editingNoteId.value = null
      creatingNew.value = false
      draft.value = ''
      // 自动选中第一个笔记
      if (notes.value.length > 0 && (!activeNoteId.value || activeNoteId.value === '__new__')) {
        activeNoteId.value = notes.value[0].note_id
      }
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

// --- 切换笔记 ---
async function switchNote(noteId) {
  if (noteId === activeNoteId.value) return
  if (isEditing.value && dirty.value) {
    const ok = await confirmDiscard()
    if (!ok) return
  }
  editingNoteId.value = null
  creatingNew.value = false
  draft.value = ''
  activeNoteId.value = noteId
  closeCatalog()
}

// --- 创建空白笔记（不自动保存，进入编辑态等用户操作） ---
function createBlankNote() {
  if (!canCreate.value || notes.value.length >= maxNotes.value) return
  // 如果当前正在编辑且有未保存内容，先确认放弃
  if (isEditing.value && dirty.value) {
    // 同步执行会跳过确认，这里用 setTimeout 延迟执行
    confirmDiscard().then(ok => {
      if (ok) doCreateBlank()
    })
    return
  }
  doCreateBlank()
}

function doCreateBlank() {
  creatingNew.value = true
  editingNoteId.value = '__new__'
  activeNoteId.value = '__new__'
  draft.value = ''
  closeCatalog()
}

// --- 编辑 ---
function startEditing() {
  if (!activeNote.value?.can_edit) return
  closeCatalog()
  editingNoteId.value = activeNoteId.value
  draft.value = activeNote.value.content ?? ''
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
    discardChanges()
    return true
  } catch {
    return false
  }
}

function discardChanges() {
  if (creatingNew.value) {
    // 取消新建：回到第一个笔记或空状态
    creatingNew.value = false
    editingNoteId.value = null
    draft.value = ''
    if (notes.value.length > 0) {
      activeNoteId.value = notes.value[0].note_id
    } else {
      activeNoteId.value = null
    }
  } else {
    draft.value = originalContent.value
    editingNoteId.value = null
  }
}

async function cancelEditing() {
  if (await confirmDiscard()) {
    // confirmDiscard 内部已调用 discardChanges
  }
}

// --- 保存 ---
async function saveActiveNote() {
  if (saving.value || !dirty.value) return
  if (creatingNew.value && !canCreate.value) return
  if (!creatingNew.value && !activeNote.value?.can_edit) return
  if (draftBytes.value > MAX_NOTE_BYTES) {
    ElMessage.warning('笔记内容不能超过 1 MiB')
    return
  }
  saving.value = true
  try {
    if (creatingNew.value) {
      // 新建笔记：POST 创建
      const note = await api.post(`/tasks/${props.taskId}/note`, { content: draft.value })
      notes.value.push(note)
      activeNoteId.value = note.note_id
      creatingNew.value = false
      editingNoteId.value = null
      draft.value = ''
      ElMessage.success('笔记已创建')
    } else {
      // 更新已有笔记：PUT
      const noteId = activeNote.value.note_id
      const updated = await api.put(`/tasks/${props.taskId}/note/${noteId}`, {
        content: draft.value,
        version: activeNote.value.version,
      })
      const idx = notes.value.findIndex(n => n.note_id === noteId)
      if (idx !== -1) notes.value[idx] = updated
      draft.value = updated.content ?? ''
      editingNoteId.value = null
      ElMessage.success('笔记已保存')
    }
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
        creatingNew.value = false
        await loadNotes()
      } catch {
        // 用户选择保留当前草稿
      }
    } else {
      ElMessage.error(error.message || '保存笔记失败')
    }
  } finally {
    saving.value = false
  }
}

// --- 删除 ---
async function removeActiveNote() {
  if (!activeNote.value || !activeNote.value.can_edit) return
  deleting.value = true
  try {
    const noteId = activeNote.value.note_id
    await api.delete(`/tasks/${props.taskId}/note/${noteId}`, { params: { version: activeNote.value.version } })
    notes.value = notes.value.filter(n => n.note_id !== noteId)
    editingNoteId.value = null
    draft.value = ''
    // 自动选中下一个笔记
    if (notes.value.length > 0) {
      activeNoteId.value = notes.value[0].note_id
    } else {
      activeNoteId.value = null
    }
    closeCatalog()
    ElMessage.success('笔记已删除')
  } catch (error) {
    if (error.code === 'NOTE_VERSION_CONFLICT') {
      ElMessage.warning(error.message)
      await loadNotes()
    } else {
      ElMessage.error(error.message || '删除笔记失败')
    }
  } finally {
    deleting.value = false
  }
}

// --- 导入 ---
function triggerImport() {
  if (!canCreate.value && !activeNote.value?.can_edit && !creatingNew.value) return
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

  // 如果当前正在编辑且有内容，提示确认后替换
  if (isEditing.value && draft.value) {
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
    draft.value = content
    return
  }

  // 不在编辑态：进入新建编辑态，加载文件内容到草稿（不自动保存）
  if (notes.value.length >= maxNotes.value && !creatingNew.value) {
    ElMessage.warning(`最多允许 ${maxNotes.value} 篇笔记`)
    return
  }
  creatingNew.value = true
  editingNoteId.value = '__new__'
  activeNoteId.value = '__new__'
  draft.value = content
  closeCatalog()
}

// --- 下载 ---
async function downloadActiveNote() {
  if (!activeNote.value) return
  try {
    const params = new URLSearchParams()
    if (props.libId) params.set('lib_id', props.libId)
    const query = params.toString() ? `?${params}` : ''
    const noteId = activeNote.value.note_id
    const response = await fetch(`/api/tasks/${props.taskId}/note/${noteId}/download${query}`, { credentials: 'same-origin' })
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

// --- 拖拽排序 ---
async function onDragEnd() {
  const noteIds = notes.value.map(n => n.note_id)
  try {
    await api.put(`/tasks/${props.taskId}/note-sort-order`, { note_ids: noteIds })
  } catch (error) {
    // 排序保存失败不阻断操作，静默处理
    console.warn('保存笔记排序失败:', error)
  }
}

// --- 目录 ---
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
  if (!loaded.value) await loadNotes()
  if (!activeNote.value || isEditing.value) return false
  catalogOpen.value = true
  await refreshCatalogHeadings()
  return true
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

// --- 生命周期 ---
watch(() => props.active, (active) => {
  if (active && !loaded.value && !loading.value) loadNotes()
  if (!active) closeCatalog()
}, { immediate: true })

watch(isEditing, (editing) => {
  if (editing) observeEditorFullscreen()
  else clearFullscreenObserver()
})

watch(() => activeNote.value?.content, refreshCatalogHeadings, { flush: 'post' })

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

/* ===== 多笔记 Tab 栏 ===== */
.note-tabs-bar {
  display: flex;
  align-items: center;
  gap: 2px;
  margin-bottom: 10px;
  padding: 3px;
  border: 1px solid var(--y2w-glass-border);
  border-radius: var(--y2w-r-md);
  background: var(--y2w-glass-bg);
  overflow-x: auto;
  scrollbar-width: thin;
  scrollbar-color: var(--y2w-bg-8) transparent;
}

.note-tabs-bar::-webkit-scrollbar { height: 4px; }
.note-tabs-bar::-webkit-scrollbar-track { background: transparent; }
.note-tabs-bar::-webkit-scrollbar-thumb {
  border-radius: 4px;
  background: var(--y2w-bg-8);
}

.note-tab {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 5px 10px;
  border: 1px solid transparent;
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-text-muted);
  font: 500 12px var(--y2w-font);
  cursor: pointer;
  white-space: nowrap;
  transition: all var(--y2w-duration) var(--y2w-ease);
  user-select: none;
}

.note-tab:hover {
  color: var(--y2w-text);
  background: var(--y2w-bg-3);
}

.note-tab.active {
  color: var(--y2w-text-h);
  background: var(--y2w-green-surface-soft);
  border-color: var(--y2w-green-border-soft);
}

.note-tab-drag-handle {
  cursor: grab;
  opacity: .35;
  font-size: 11px;
  transition: opacity var(--y2w-duration);
}

.note-tab:hover .note-tab-drag-handle {
  opacity: .7;
}

.note-tab-drag-handle:active {
  cursor: grabbing;
}

.note-tab-label {
  max-width: 140px;
  overflow: hidden;
  text-overflow: ellipsis;
}

.note-tab-dirty-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--y2w-green);
  box-shadow: 0 0 6px var(--y2w-green-ring);
  flex-shrink: 0;
}

.note-tab-ghost {
  opacity: .4;
}

.note-tab-add {
  width: 28px;
  height: 28px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  padding: 0;
  border: 1px dashed var(--y2w-border-stronger);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-text-muted);
  background: transparent;
  font-size: 16px;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}

.note-tab-add:hover {
  color: var(--y2w-green);
  border-color: var(--y2w-green-border-strong);
  background: var(--y2w-green-glow);
}

.note-tab-add-disabled {
  opacity: .35;
  cursor: not-allowed;
}

.note-tab-add-disabled:hover {
  color: var(--y2w-text-muted);
  border-color: var(--y2w-border-stronger);
  background: transparent;
}

/* ===== 目录浮层 ===== */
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
  border: 1px solid var(--y2w-green-border-soft);
  border-radius: 13px;
  color: var(--y2w-text);
  background: var(--y2w-surface-7);
  box-shadow: 0 16px 42px var(--y2w-shadow-heavy), inset 0 1px 0 var(--y2w-bg-4);
  backdrop-filter: blur(20px);
  transform: translateY(-50%);
}

.note-catalog-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 13px;
  border-bottom: 1px solid var(--y2w-border-soft);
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
  border: 1px solid var(--y2w-border-soft);
  border-radius: 7px;
  color: var(--y2w-text-muted);
  background: var(--y2w-bg-2);
  cursor: pointer;
}

.note-catalog-header button:hover {
  color: var(--y2w-green);
  border-color: var(--y2w-green-border);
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
  scrollbar-color: var(--y2w-bg-9) transparent;
}

.note-catalog-content::-webkit-scrollbar { width: 6px; }
.note-catalog-content::-webkit-scrollbar-track { background: transparent; }
.note-catalog-content::-webkit-scrollbar-thumb {
  border: 1px solid transparent;
  border-radius: 6px;
  background: var(--y2w-bg-9);
  background-clip: padding-box;
}

.note-catalog-content :deep(.md-editor-catalog) {
  --md-color: var(--y2w-text-soft);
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
.note-catalog-empty small { color: var(--y2w-text-muted-2); font-size: 10px; }

@media (max-width: 900px) {
  .note-catalog-backdrop { background: var(--y2w-overlay-4); }
  .note-catalog-panel {
    top: 0;
    bottom: 0;
    left: 0;
    width: min(86vw, 340px);
    max-height: none;
    border-radius: 0 14px 14px 0;
    background: var(--y2w-surface-9);
    transform: none;
  }
}

/* ===== 工具栏 ===== */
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
  background: var(--y2w-bg-10);
}

.note-status-dot.dirty {
  background: var(--y2w-green);
  box-shadow: 0 0 8px var(--y2w-green-ring);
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
  border: 1px solid var(--y2w-border-strong);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-text);
  background: var(--y2w-bg-5);
  box-shadow: inset 0 1px 0 var(--y2w-inset-hi), inset 0 -1px 0 var(--y2w-bg-3), inset 1px 0 0 var(--y2w-bg-3), inset -1px 0 0 var(--y2w-bg-3), 0 1px 3px var(--y2w-inset-lo);
  font: 500 12px var(--y2w-font);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}

.note-btn:hover:not(:disabled) {
  color: var(--y2w-text-h);
  background: var(--y2w-bg-6);
  border-color: var(--y2w-border-strongest);
}

.note-btn-delete:hover:not(:disabled) {
  background: var(--y2w-danger-bg);
  border-color: var(--y2w-border-strong);
  color: var(--y2w-text-h);
  box-shadow: inset 0 1px 0 var(--y2w-danger-glow-hover), inset 0 -1px 0 var(--y2w-bg-3), inset 1px 0 0 var(--y2w-bg-3), inset -1px 0 0 var(--y2w-bg-3), 0 1px 3px var(--y2w-inset-lo);
}

.note-btn-cancel:hover:not(:disabled) {
  background: var(--y2w-danger-bg);
  border-color: var(--y2w-border-strong);
  color: var(--y2w-text-h);
  box-shadow: inset 0 1px 0 var(--y2w-danger-glow-hover), 0 1px 3px var(--y2w-inset-lo);
}

.note-btn:disabled {
  opacity: .5;
  cursor: not-allowed;
}

/* ===== 空状态 ===== */
.note-empty-state {
  min-height: 240px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 30px 16px;
  text-align: center;
  border: 1px solid var(--y2w-glass-border);
  border-radius: var(--y2w-r-md);
  background: var(--y2w-glass-bg);
  box-shadow: 0 2px 12px var(--y2w-shadow-soft), inset 0 1px 0 var(--y2w-bg-3);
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
  border: 1px solid var(--y2w-border-strong);
}

/* ===== 编辑器 / 预览 ===== */
.note-preview-shell,
.note-md-editor {
  overflow: hidden;
  border: 1px solid var(--y2w-glass-border) !important;
  border-radius: var(--y2w-r-md) !important;
  background: var(--y2w-glass-bg) !important;
  box-shadow: 0 2px 12px var(--y2w-shadow-soft), inset 0 1px 0 var(--y2w-bg-3);
}

.note-md-editor {
  height: 560px;
  --md-bk-color: var(--y2w-glass-bg);
  --md-border-color: var(--y2w-glass-border);
  --md-color: var(--y2w-text);
  --md-hover-color: var(--y2w-bg-6);
}

.note-md-preview {
  --md-bk-color: transparent !important;
  background-color: transparent !important;
}

.note-md-editor.md-editor-fullscreen,
.note-md-editor:fullscreen {
  width: 100vw !important;
  height: 100dvh !important;
  max-width: none !important;
  max-height: none !important;
  border: 0 !important;
  border-radius: 0 !important;
  background: var(--y2w-panel-bg) !important;
  --md-bk-color: var(--y2w-panel-bg);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
  z-index: 10000 !important;
}

.note-preview-shell :deep(.md-editor),
.note-preview-shell :deep(.md-editor-preview-wrapper),
.note-preview-shell :deep(.md-editor-preview) {
  background: transparent !important;
}

/* 阅读态的正文留白。**必须打在这儿，不能打在 .md-editor-preview-wrapper 上** ——
   两个原因叠在一起：

   1. MdPreview 根本不渲染 wrapper。它是 `.md-editor > .md-editor-preview` 两层，
      wrapper 只有 MdEditor 的分栏视图才有。原来那条 `:deep(.md-editor-preview-wrapper)`
      选择器写得没错，但页面里没有这个元素 —— **不报错，静默失效**，
     于是正文四边直接贴住 .note-preview-shell 的边框。
   2. 库还刻意把阅读态的 padding 归零了（style.css:853）：
        .md-editor-previewOnly .md-editor-preview { padding-block: 0; padding-inline: 0 }
      `.md-editor-previewOnly` 是 MdPreview 挂在根上的类，这条就是冲着阅读态来的，
      它假定使用方自己套一层带内边距的容器 —— 那一层就是我们这个 shell。

   特异性：本块带 scoped 属性，`.note-preview-shell[data-v-x] .md-editor-preview` 是
   (0,3,0)，压过库那条 (0,2,0)。编辑器侧不受影响：那里没有 .md-editor-previewOnly，
   库自己给的 10/20px 内边距照常生效。 */
.note-preview-shell :deep(.md-editor-preview) {
  padding: 20px 24px !important;
  min-height: 220px;
}

.note-preview-shell :deep(.md-editor-preview) {
  color: var(--y2w-text) !important;
}

/* ===== 接管 md-editor-v3 的预览排版层 =====
   md-editor-v3 通过 style.css 里的 `@import '@vavt/markdown-theme/css/all.css'`
   带进来整套约 30 个 --md-theme-* 变量，值全是按"白底页面"挑的硬编码色，我们
   从没覆盖过。这一层和三套主题的问题都有关：

   - 标题恒为深色：--md-theme-color 恒等于 --md-color，而 style.css:751 只有一条
     **无条件**的 `.md-editor{--md-color:#3f4a54}`，没有 .md-editor-dark 版本
     （那是个叫 .md-editor-catalog-dark 的别的选择器）。所以 theme="dark" 改不动它，
     标题在五套主题下永远是 #3f4a54。上面那条 `color: … !important` 治不了它 ——
     打在父元素上只设了**继承值**，而 h1 上的 color 是**直接规则**，直接规则赢过继承。
   - 表格斑马纹恒为近黑：all.css 里 .md-editor 那条给 #fafafa、.md-editor-dark
     那条给 #0c0c0c，两条特异性都是 (0,2,0)，**暗色在后所以恒胜**。改 theme prop
     也救不了，必须这里覆盖。

   特异性：本块带 scoped 属性，实际是 (0,3,0)，压过 all.css 的两条 (0,2,0)。
   值一律写成 var(--y2w-*)，所以五套主题自动跟随，不需要逐主题重复。
   注意编辑器侧的选择器不能写 `.note-md-editor .md-editor …` —— MdEditor 的根元素
   同时**就是** .note-md-editor 和 .md-editor（同一个元素），那样写要求嵌套，匹配不到。 */
.note-preview-shell :deep(.md-editor-preview),
.note-md-editor :deep(.md-editor-preview) {
  /* 正文 / 引用 / figcaption 的基准色，也是标题色的上游 */
  --md-theme-color: var(--y2w-text);
  --md-theme-color-reverse: var(--y2w-bg-inverse);
  --md-theme-color-hover: var(--y2w-bg-hover);
  --md-theme-color-hover-inset: var(--y2w-bg-5);

  --md-theme-heading-color: var(--y2w-text-h);
  --md-theme-heading-border: none;

  --md-theme-link-color: var(--y2w-green);
  --md-theme-link-hover-color: var(--y2w-green-bright);

  --md-theme-border-color: var(--y2w-border);
  --md-theme-border-color-inset: var(--y2w-border-light);
  --md-theme-border-color-reverse: var(--y2w-border-strong);

  --md-theme-bg-color: var(--y2w-bg-card);
  --md-theme-bg-color-inset: var(--y2w-bg-elevated);

  --md-theme-quote-color: var(--y2w-text-dim);
  --md-theme-quote-border: 4px solid var(--y2w-green-border);
  --md-theme-quote-bg-color: var(--y2w-quote-bg);

  --md-theme-table-stripe-color: var(--y2w-table-stripe);
  --md-theme-table-tr-bg-color: transparent;
  --md-theme-table-td-border-color: var(--y2w-border);

  /* 代码块底色。--md-theme-code-before-bg-color 默认指向它，所以代码块顶栏
     也跟着走；不设的话浅色主题下会留一条近黑顶栏。 */
  --md-theme-code-block-bg-color: var(--y2w-code-bg);
  --md-theme-code-block-color: var(--y2w-text);
  --md-theme-code-inline-color: var(--y2w-green);
  --md-theme-code-inline-bg-color: var(--y2w-green-surface-soft);
  --md-theme-code-active-color: var(--y2w-green-bright);
  /* 复制提示气泡。底色是 --y2w-panel-bg 就必须配 --y2w-text ——
     --y2w-text-inverse 语义是"浅底上的深字"（#303133），配近黑气泡会变成黑底黑字。 */
  --md-theme-code-copy-tips-color: var(--y2w-text);
  --md-theme-code-copy-tips-bg-color: var(--y2w-panel-bg);

  --md-theme-radius-s: var(--y2w-r-sm);
  --md-theme-radius-m: var(--y2w-r-md);
}

/* 语法 token 的配色来自 hljs 样式表：按 theme prop 选 atom-one-light / atom-one-dark，
   从 unpkg **运行时注入**，所以令牌覆盖不到，也正因为覆盖不到，那部分保持原样才对。
   唯独它的 background 要压掉 —— 底色交给 --y2w-code-bg，否则浅色主题下 hljs 自带的
   #fafafa 会和代码块顶栏的令牌色对不上。 */
.note-preview-shell :deep(.md-editor-preview .hljs),
.note-md-editor :deep(.md-editor-preview .hljs) {
  background: transparent !important;
}

.note-preview-shell :deep(.md-editor-preview .md-editor-code .md-editor-code-head) {
  position: relative !important;
  top: auto !important;
  z-index: 1 !important;
}

.note-preview-shell :deep(.md-editor-preview .mermaid) {
  max-width: 100%;
  overflow-x: auto;
}

.note-preview-shell :deep(.md-editor-preview .mermaid svg) {
  max-width: 100%;
  height: auto;
}

.note-preview-shell :deep(.mermaid foreignObject body),
.note-preview-shell :deep(.mermaid foreignObject div),
.note-preview-shell :deep(.mermaid foreignObject span),
.note-preview-shell :deep(.mermaid foreignObject p) {
  color: var(--y2w-text-bright) !important;
}

.note-md-editor :deep(.mermaid foreignObject),
.note-md-editor :deep(.mermaid foreignObject body),
.note-md-editor :deep(.mermaid foreignObject div),
.note-md-editor :deep(.mermaid foreignObject span),
.note-md-editor :deep(.mermaid foreignObject p) {
  color: var(--y2w-text-bright) !important;
}

.note-md-editor :deep(.md-editor-toolbar-wrapper) {
  background: var(--y2w-bg-2) !important;
  border-bottom-color: var(--y2w-glass-border) !important;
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
  /* 同上，要打在 .md-editor-preview 上（wrapper 在阅读态不存在） */
  .note-preview-shell :deep(.md-editor-preview) {
    padding: 16px !important;
  }
  .note-tab-label {
    max-width: 80px;
  }
}
</style>

<!-- 非 scoped：Mermaid foreignObject 文字颜色 -->
<style>
foreignObject,
foreignObject body,
foreignObject div,
foreignObject span,
foreignObject p {
  color: var(--y2w-text-bright) !important;
}
.md-editor-dark foreignObject,
.md-editor-dark foreignObject body,
.md-editor-dark foreignObject div,
.md-editor-dark foreignObject span,
.md-editor-dark foreignObject p {
  color: var(--y2w-text-bright) !important;
}
</style>
