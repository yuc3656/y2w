/**
 * 纯文本 → 阅读模式用的 Markdown。
 *
 * 为什么单独一个模块、而不是放进 utils/markdown.js：那边为了给两个 MdPreview
 * 提供清洗与 mermaid 配置，在模块顶层就 import 了 md-editor-v3 和 mermaid
 * （约 850KB）。这份转换只需要字符串处理，却要用在任务详情视图里 —— 一旦从
 * utils/markdown.js 引，mermaid 就会被拽进视图的主 chunk，正是那边
 * `defineAsyncComponent` 注释里在躲的东西。所以这里保持零依赖。
 *
 * 两个动作：
 *   1. **软换行按 Markdown 语义折叠**。后端排版是"一句一行 + 段落间空行"
 *      （见 task_service.format_transcript），而 Markdown 会把段落内的单个换行
 *      折成空格 —— 正好得到"连贯的段落"，这就是阅读模式想要的效果，所以这里
 *      **不**把单换行转成硬换行（行尾两空格或 <br>）。
 *   2. **行首的块级标记转义**。转写里偶尔会出现以 `#`、`-`、`1.` 开头的行，
 *      不转义就会被当成标题 / 列表 / 有序列表，正文结构被改写（最坏情况是后面
 *      一整段被吞进一个列表里）。转义只作用于行首那个字符，正文内容本身不变。
 *
 * 连续空行一律压缩成一个空行：多余的空白行在 Markdown 里没有意义，只是噪音。
 */
const ESCAPE_BLOCK_MARKER = /^(\s*)(#{1,6}(?:\s|$)|>|[-+*](?:\s|$)|`{3,}|~{3,})/
const ESCAPE_ORDERED_MARKER = /^(\s*)(\d{1,9})([.)])(?:\s|$)/

function escapeLineStart(line) {
  const block = ESCAPE_BLOCK_MARKER.exec(line)
  if (block) return `${block[1]}\\${line.slice(block[1].length)}`
  const ordered = ESCAPE_ORDERED_MARKER.exec(line)
  if (ordered) {
    /* 反斜杠要落在点/括号上：`1\.` 才是转义，`\1` 会被当成反斜杠 + 字符 */
    return `${ordered[1]}${ordered[2]}\\${line.slice(ordered[1].length + ordered[2].length)}`
  }
  return line
}

export function plainTextToMarkdown(text) {
  const normalized = String(text ?? '').replace(/\r\n?/g, '\n')
  const lines = normalized.split('\n').map(line => (line.trim() ? escapeLineStart(line) : ''))
  return lines.join('\n').replace(/\n{3,}/g, '\n\n').trim()
}
