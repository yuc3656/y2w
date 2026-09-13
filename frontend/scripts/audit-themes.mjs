/**
 * 主题块审计。两类问题：
 *
 *  A. 漏映射 —— :root 里是**颜色**、但某个主题块里没有它。
 *     这类最危险：亮色主题下会静默继承暗夜的值，表现为"某处一块黑"。
 *     非颜色 token（字体/时长/圆角/含 var 的复合值）不覆盖是对的，不算漏。
 *
 *  B. 对比度 —— 把所有"看起来是文字"的 token 拿去和该主题的 bg / bg-card 算对比度，
 *     低于 3.0 的挑出来人工判断。文字在卡片上的情况比在页面上更常见，
 *     所以两个底色都算一遍，取更差的那个。
 *
 * 用法: node scripts/audit-themes.mjs
 */
import fs from 'node:fs';

import { fileURLToPath } from 'node:url';
import path from 'node:path';

/* 脚本装在 frontend/scripts/，tokens.css 在 ../src/styles/。
   用脚本自身位置推路径，换机器、换克隆目录都能跑。 */
const HERE = path.dirname(fileURLToPath(import.meta.url));
const SRC_DIR = path.join(HERE, '..', 'src');
const TOKENS_CSS = path.join(SRC_DIR, 'styles', 'tokens.css');
const CSS = fs.readFileSync(TOKENS_CSS, 'utf8');

/* ---------- 解析 :root 与各主题块 ---------- */
function blockOf(selector) {
  const i = CSS.indexOf(selector + ' {');
  if (i < 0) return {};
  const j = CSS.indexOf('\n}', i);
  const out = {};
  for (const m of CSS.slice(i, j).matchAll(/^\s*(--y2w-[a-z0-9-]+)\s*:\s*([^;]+);/gm)) out[m[1]] = m[2].trim();
  return out;
}
const root = blockOf(':root');
const themes = {};
for (const m of CSS.matchAll(/^html\[data-theme="([a-z]+)"\] \{/gm)) themes[m[1]] = blockOf(`html[data-theme="${m[1]}"]`);
const NAMES = ['graphite', 'read', 'eyecare', 'light'];

/* ---------- 颜色工具 ---------- */
function parse(v) {
  let m;
  if (typeof v !== 'string') return null;
  if (v.startsWith('var(')) return null;                       // 复合值，交给被引用者
  if ((m = v.match(/^#([0-9a-f]{3})$/i))) { const h = m[1].split('').map((c) => parseInt(c + c, 16)); return { r: h[0], g: h[1], b: h[2], a: 1 }; }
  if ((m = v.match(/^#([0-9a-f]{6})$/i))) { const h = m[1].match(/../g).map((c) => parseInt(c, 16)); return { r: h[0], g: h[1], b: h[2], a: 1 }; }
  if ((m = v.match(/^rgba?\(([^)]+)\)$/i))) {
    const p = m[1].split(',').map((x) => parseFloat(x.trim()));
    if (p.length < 3 || p.some(Number.isNaN)) return null;
    return { r: p[0], g: p[1], b: p[2], a: p[3] === undefined ? 1 : p[3] };
  }
  return null;
}
const lin = (x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
const L = (c) => 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
const over = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
const ratio = (a, b) => { const l1 = L(a), l2 = L(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };
/* 多级 var 展开 */
function resolve(v, seen = new Set()) {
  return String(v).replace(/var\((--y2w-[a-z0-9-]+)\)/g, (_, n) => {
    if (seen.has(n)) return v;
    seen.add(n);
    return root[n] ?? v;
  });
}

/* ---------- A0. 值合法性 ----------
   放在最前面：parse() 解析不了的字符串会被后面所有检查静默跳过。
   曾经在这里栽过 —— 生成器漏了格式化，写出 "[object Object]"，审计一片绿。 */
console.log('A0. 值合法性（解析不了的值会被后续检查静默跳过，所以必须先拦）');
console.log('─'.repeat(74));
let bad = 0;
for (const [label, blk] of [[':root', root], ...NAMES.map((t) => [t, themes[t]])]) {
  for (const [k, v] of Object.entries(blk)) {
    /* 只认真正的坏味道。不要用"开头像不像颜色"来判 —— 字体栈、时长、圆角
       都合法地不以 # 或 数字开头。 */
    if (/\[object\s|\bundefined\b|\bNaN\b|^\s*null\s*$/.test(v)) { console.log(`  !! ${label}: ${k} = ${v}`); bad++; }
  }
}
console.log(bad ? `\n  ${bad} 处非法值 —— 下面 A/B 的结论不可信\n` : '  全部合法 ✓\n');

/* ---------- A. 漏映射 ---------- */
console.log('A. 漏映射检查（:root 是颜色但主题未覆盖 ⇒ 会漏出暗夜色）');
console.log('─'.repeat(74));
let leaks = 0;
const colorKeys = Object.keys(root).filter((k) => parse(root[k]));
console.log(`:root 共 ${Object.keys(root).length} 个 token，其中颜色 ${colorKeys.length} 个\n`);
for (const t of NAMES) {
  const miss = colorKeys.filter((k) => themes[t][k] === undefined);
  if (miss.length) { leaks += miss.length; console.log(`  ${t}: ${miss.length} 个 → ${miss.map((k) => k + '=' + root[k]).join(', ')}`); }
  else console.log(`  ${t}: 全部覆盖 ✓（其中 ${Object.keys(themes[t]).length} 个是本主题的值）`);
}
if (!leaks) console.log('\n  无漏映射\n');
else console.log('');

/* ---------- 引用统计：谁在用、用在哪个属性上 ----------
   靠 token 名猜"这是文字还是底色"猜不准（--y2w-danger-lighter 是文字，
   --y2w-green-muted 是底色，名字上看不出区别）。改成看它实际出现的属性：
   只有落在 color 上的才算"要读的文字"，落在 background/border/box-shadow
   上的半透明色本来就该贴着底色（对比度约 1.0），不该拿来判可读性。 */
/* 只认真正画出"字"的属性。白名单而不是后缀匹配 ——
   后缀匹配会把 `--md-bk-color: var(--y2w-panel-bg)` 这类自定义属性赋值算成前景，
   而 border-color / outline-color 画的是线条不是字，同样不该按可读性判。 */
const FG_PROPS = new Set(['color', '-webkit-text-fill-color', 'text-decoration-color', 'caret-color']);
/* 这些字是配在**强调色底**上的（绿按钮、悬停亮底），拿页面底色算对比度没有意义。
   它们该和 --y2w-green / 对应底色配对检查，属于阶段四逐页走查的活。 */
const ON_ACCENT = /(--y2w-on-|--y2w-green-on$|--y2w-text-inverse$)/;
/* 刻意压低的层级：禁用态、占位符、极淡的辅助字。低于 3.0 是设计意图，不是缺陷。
   --y2w-border 也在此列：它本来是边框色，唯一一处作为文字是 .link-sep 的 "|" 分隔符
   （暗夜下 1.66，本来就是最淡的那类）。 */
const BY_DESIGN_DIM = /(disabled|faint|placeholder|green-dim|--y2w-text-(dim|half)|-w-2\d$|-w-30$|--y2w-border$)/;
const usage = {};       // 总引用次数
const asText = {};      // 作为前景文字色的次数
(function walk(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = dir + '/' + e.name;
    if (e.isDirectory()) { walk(p); continue; }
    if (!/\.(vue|css|js)$/.test(e.name)) continue;
    const src = fs.readFileSync(p, 'utf8');
    for (const m of src.matchAll(/var\((--y2w-[a-z0-9-]+)/g)) {
      const k = m[1];
      usage[k] = (usage[k] || 0) + 1;
      // 回退到本声明开头，取属性名
      const at = m.index;
      const start = Math.max(src.lastIndexOf(';', at), src.lastIndexOf('{', at), src.lastIndexOf('}', at)) + 1;
      const prop = (src.slice(start, at).match(/^\s*([-a-zA-Z]+)\s*:/) || [, ''])[1];
      /* 白名单，不要用"以 -color 结尾"来判 —— 那样会把
         `--md-bk-color: var(--y2w-panel-bg)` 这类**自定义属性赋值**算成绘制前景色，
         于是 panel-bg / bg-3 全被当成文字，输出一片假阳性。 */
      if (FG_PROPS.has(prop)) asText[k] = (asText[k] || 0) + 1;
    }
  }
})(SRC_DIR);

/* ---------- B. 对比度 ----------
   带"暗夜基准"列：暗夜是现状，所以真正要关心的是"比暗夜更差"，
   而不是"绝对低于 3.0"—— 有些层级在暗夜下本来就低于 3.0，那是既有设计。 */
function contrastOf(blk, k) {
  const bg = parse(blk['--y2w-bg']);
  const card = parse(blk['--y2w-bg-card']);
  const c = parse(blk[k]);
  if (!c || !bg || !card) return null;
  const fg = c.a === 1 ? c : over(c, bg);
  return Math.min(ratio(fg, bg), ratio(fg, card));
}
console.log('B. 对比度检查（**用作文字色**的 token × 该主题的 bg / bg-card，取更差者）');
console.log('   暗夜 = 现状基准；「vs暗夜」为负说明比现状更差，那才是需要修的。');
console.log('─'.repeat(74));
for (const t of NAMES) {
  const merged = { ...root, ...themes[t] };
  const rows = [];
  for (const k of Object.keys(merged)) {
    if (!asText[k] || ON_ACCENT.test(k)) continue;       // 没被当文字用过 / 配在强调色底上
    const r = contrastOf(merged, k);
    if (r === null) continue;
    const base = contrastOf(root, k);
    if (r < 3.0 && !BY_DESIGN_DIM.test(k)) rows.push([k, merged[k], r, base, usage[k]]);
  }
  rows.sort((a, b) => (a[2] - (a[3] ?? 9)) - (b[2] - (b[3] ?? 9)));
  console.log(`\n  ${t}  (bg ${merged['--y2w-bg']}, card ${merged['--y2w-bg-card']})`);
  if (!rows.length) console.log('    ✓ 无问题项');
  else for (const [k, v, r, base, n] of rows) {
    const d = base === null ? '' : `  vs暗夜 ${base.toFixed(2)} (${(r - base) >= 0 ? '+' : ''}${(r - base).toFixed(2)})`;
    console.log(`    !! ${r.toFixed(2).padStart(5)}  ${k} = ${v}   (引用 ${n} 处)${d}`);
  }
  const dim = Object.keys(merged).filter((k) => asText[k] && !ON_ACCENT.test(k) && BY_DESIGN_DIM.test(k) && contrastOf(merged, k) < 3.0);
  if (dim.length) console.log(`    ok 刻意压低 ${dim.length} 个（禁用态/占位符，低于 3.0 属设计意图）`);
}

/* ---------- C. 无人引用的 token ---------- */
usage['--y2w-color-scheme'] = 1;   // 由 style.css 的 `color-scheme:` 消费，写法不带 var()
for (const k of ['--y2w-font-size', '--y2w-line-height', '--y2w-letter-spacing']) usage[k] = 1;
const unused = Object.keys(root).filter((k) => !usage[k]);
console.log('\n' + '─'.repeat(74));
console.log(`C. 定义了但全项目无人引用的 token：${unused.length} 个`);
if (unused.length) console.log('   ' + unused.join('\n   '));
console.log('\n说明：C 类不参与 B 的判断 —— 没人渲染的 token 谈不上"看不清"。');
console.log('     它们是阶段四要处理的冗余；但先确认一下是不是漏了引用（那就成了缺样式）。');

/* ---------- D. 绕过令牌体系的写死颜色 ----------
   这一段的由来：前面 A/B/C 全部基于 `var(--y2w-*)` 引用做统计，所以有两类东西
   它们**天生看不见**，曾经因此整类漏掉过：
     1. SVG 的 fill=/stroke= **表现属性** —— 不是 CSS 声明，不经过 var()
        而且表现属性还**不支持** var()，必须写成 style="fill: var(--y2w-x)"
     2. JS 里 style.setProperty / cssText 设的运行时颜色 —— 不在样式表里
   两类都会让元素在浅色主题下保持暗夜外观，且 A/B/C 一律报绿。 */
console.log('\n' + '─'.repeat(74));
const ALLOW = [
  /styles[\\/]tokens\.css/,        // 令牌定义本身
  /utils[\\/]theme\.js/,           // 主题预览色板，必须逐主题写死
];
const LITERAL = /#[0-9a-fA-F]{3,8}\b|rgba?\(\s*[0-9]|hsla?\(\s*[0-9]/;
const DIM = /currentColor|transparent/i;

/* 必须先剥注释。这个检查是**行级**的，而注释里情有可原会引用一个写死色
   （例如解释"这里原先写死 #3f4a54，所以标题在五套主题下都是同一个深色"）——
   不剥的话，说明文字本身会被当成写死色报出来。本节第一次跑就被自己的注释误报
   了两处。一个会误报自己文档的检查，人很快就会开始无视它，那它就白写了。

   剥的时候用等长空白替换，保住行号不变（报错位置要能对上真实文件）。
   字符串里的 /* 也会被误剥，但这是启发式提醒、不是门禁，不值得为它上解析器。 */
function stripComments(src) {
  return src
    .replace(/\/\*[\s\S]*?\*\//g, (m) => m.replace(/[^\n]/g, ' '))
    /* Vue 模板里的 <!-- -->。少这一条会**漏报**也**误报**：漏报是因为剥不掉，
       注释里的字面量照样进 D/E；误报是因为注释里正当地引用一个写法（"别写成
       theme="dark""）就被当成真写了。E 段的反向测试第二次跑就被这条坑到。 */
    .replace(/<!--[\s\S]*?-->/g, (m) => m.replace(/[^\n]/g, ' '))
    // `//` 前面不能是冒号，否则会把 'https://…' 的后半截吃掉
    .replace(/(^|[^:])\/\/[^\n]*/g, (m, p1) => p1 + ' '.repeat(m.length - p1.length));
}

let suspicious = 0;
for (const f of (function walk2(d, out = []) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = d + '/' + e.name;
    e.isDirectory() ? walk2(p, out) : /\.(vue|css|js)$/.test(e.name) && out.push(p);
  }
  return out;
})(SRC_DIR)) {
  if (ALLOW.some((re) => re.test(f))) continue;
  stripComments(fs.readFileSync(f, 'utf8')).split('\n').forEach((line, i) => {
    if (!LITERAL.test(line) || DIM.test(line)) return;
    /* 只看真正会画出颜色的位置：CSS 声明、SVG 表现属性、JS 里给颜色属性赋值。
       setProperty / cssText 必须单独列 —— 它们的写法是 setProperty('background', '…')，
       属性名后面跟的是引号和逗号，`background\s*[:=]` 匹配不到。
       反向测试时正是这里漏掉了一种，别删。 */
    const STYLE_SITE = /(fill|stroke|color|background|border|shadow|outline|caret)\s*[:=]|setProperty\s*\(|cssText/;
    if (!STYLE_SITE.test(line)) return;
    console.log(`  !! ${f.replace(SRC_DIR, 'src').replace(/\\/g, '/')}:${i + 1}  ${line.trim().slice(0, 96)}`);
    suspicious++;
  });
}
console.log(`\nD. 绕过令牌体系的写死颜色：${suspicious} 处`);
if (!suspicious) console.log('   无 ✓（所有颜色都经由 var(--y2w-*)）');

/* ---------- E. md-editor-v3 预览排版层是否被完整接管 ----------
   A/B/C/D 对 md 这一层**全部失明**：md-editor-v3 通过 style.css 的
   `@import '@vavt/markdown-theme/css/all.css'` 带进整套按"白底页面"挑好的硬编码色，
   它不是 var(--y2w-*)，D 段也认不出（值来自 node_modules，不在 src/ 里），
   而 D 段还会被 CDN 注入的 hljs 样式表绕过。

   本节就是 A 段「漏映射」在这层的对应物。三个曾真实发生的故障 —— 标题恒为
   #3f4a54、表格斑马纹恒为 #0c0c0c、代码块恒为 atom-one-dark —— 都在这条检查的
   射程内；它要是一开始就在，那次是一次性全抓出来的。

   只报**库定义为字面色**（不是 var() 链）且我们没接管的那些：
   - 派生型（如 --md-theme-heading-1-color: var(--md-theme-heading-color)）
     会自动跟着上游走，不必逐个覆盖，报出来只是噪音。
   - --md-admonition-* 是另一族，靠 .md-editor-dark / .md-editor 两个分支驱动，
     我们的 theme prop 已经能带对明暗，只是没有逐主题保真度。它不叫 --md-theme-*，
     天然落在下面的前缀之外。 */
const MD_THEME_CSS = path.join(HERE, '..', 'node_modules', '@vavt', 'markdown-theme', 'css', 'default.css');
console.log('\n' + '─'.repeat(74));
if (!fs.existsSync(MD_THEME_CSS)) {
  console.log('E. 跳过：找不到 @vavt/markdown-theme（依赖未安装？）');
} else {
  const md = fs.readFileSync(MD_THEME_CSS, 'utf8');
  /* 只看 .md-editor … .md-editor-preview 基架上的定义，且值是字面色 */
  const needed = new Set();
  for (const blk of md.matchAll(/\.md-editor[^{]*\.md-editor-preview\s*\{([^}]*)\}/g)) {
    for (const m of blk[1].matchAll(/(--md-theme-[a-z0-9-]+)\s*:\s*([^;]+)/g)) {
      const val = m[2].trim();
      if (/^(var\(|none$|inherit$|transparent$)/i.test(val)) continue;
      if (!/#|rgb|hsl/i.test(val)) continue;
      needed.add(m[1]);
    }
  }
  const srcFiles = (function walk3(d, out = []) {
    for (const e of fs.readdirSync(d, { withFileTypes: true })) {
      const p = d + '/' + e.name;
      e.isDirectory() ? walk3(p, out) : /\.(vue|css|js)$/.test(e.name) && out.push(p);
    }
    return out;
  })(SRC_DIR);
  const ours = new Set();
  for (const f of srcFiles) {
    for (const m of fs.readFileSync(f, 'utf8').matchAll(/(--md-theme-[a-z0-9-]+)\s*:/g)) ours.add(m[1]);
  }
  const gap = [...needed].filter((k) => !ours.has(k)).sort();
  console.log(`   库定义的字面色变量 ${needed.size} 个，我们接管了 ${[...needed].filter((k) => ours.has(k)).length} 个`);
  if (gap.length) {
    console.log(`\n   !! 未接管 ${gap.length} 个 —— 这些在五套主题下都取库的固定值：`);
    for (const k of gap) console.log(`      ${k}`);
  } else {
    console.log('   ✓ 全部已接管');
  }

  /* 第二项：写死的 dark/light 字面量。
     这一项抓的是**另一种**漏法 —— 上面对照的是"变量有没有接管"，而
     `theme="dark"` / `mermaid.initialize({ theme: 'dark' })` 走的是第三方库的
     **明暗开关**，根本不经过 --md-theme-*。三个写死的 theme prop 当初就是这么漏的。

     同一个文件里合法地出现 'dark' 是正常的：我们自己的 `isDarkTheme() ? 'dark' : 'light'`
     正是**应该**这么写。所以这两行不算 —— 判据是"这一行里有没有依据主题的分支"
     （三元/逻辑表达式），有分支就是跟随主题，没有才是写死。 */
  let hard = 0;
  for (const f of srcFiles) {
    stripComments(fs.readFileSync(f, 'utf8')).split('\n').forEach((line, i) => {
      if (!/(?<![A-Za-z-])theme\s*[:=]\s*(['"])(dark|light)\1/.test(line)) return;
      if (/\?/.test(line)) return;                  // 三元：跟随主题
      console.log(`  !! ${f.replace(SRC_DIR, 'src').replace(/\\/g, '/')}:${i + 1}  ${line.trim().slice(0, 96)}`);
      hard++;
    });
  }
  console.log(`\n   写死的 md/mermaid 明暗字面量：${hard} 处`);
  if (!hard) console.log('   ✓ 无（明暗开关都来自 isDarkTheme()）');
}
