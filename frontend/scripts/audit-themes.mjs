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
let suspicious = 0;
for (const f of (function walk2(d, out = []) {
  for (const e of fs.readdirSync(d, { withFileTypes: true })) {
    const p = d + '/' + e.name;
    e.isDirectory() ? walk2(p, out) : /\.(vue|css|js)$/.test(e.name) && out.push(p);
  }
  return out;
})(SRC_DIR)) {
  if (ALLOW.some((re) => re.test(f))) continue;
  fs.readFileSync(f, 'utf8').split('\n').forEach((line, i) => {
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
