/**
 * 从 :root（暗夜）派生另外四套主题的 token 块。
 *
 * 为什么用生成而不是手写：228 个 token × 4 套 = 912 个值，手写既写不完也维护不了。
 * 而暗夜的 token 有极强的规律性 —— 阶梯类全是 rgba(255,255,255,α)（提亮）、
 * rgba(0,0,0,α)（压暗）、rgba(24,24,24,α)（浮层）三种形态。所以：
 *
 *   主题块 = 把暗夜的值过一遍 mapColor()，按 token 名判语境后"换基色、保 alpha"
 *
 * 关键点：**同一个 rgba(255,255,255,α) 在不同 token 名下要往相反方向走** ——
 * bg-5/border-soft 是"比底色亮一点的叠加层"，亮色主题下必须变成"比底色暗一点"（用墨色）；
 * 而 inset-hi/grad-hi 是"高光"，亮色主题下仍然是白色。这一点跟阶段一迁移时
 * "同一字面量按属性分派到不同 token"是同一个道理，只是这次判据换成了 token 名。
 *
 * 用法: node scripts/gen-themes.mjs            # 打印统计与审计，不改文件
 *       node scripts/gen-themes.mjs --write    # 把四个块追加进 tokens.css
 */
import fs from 'node:fs';

import { fileURLToPath } from 'node:url';
import path from 'node:path';

/* 脚本装在 frontend/scripts/，tokens.css 在 ../src/styles/。
   用脚本自身位置推路径，换机器、换克隆目录都能跑。 */
const HERE = path.dirname(fileURLToPath(import.meta.url));
const SRC_DIR = path.join(HERE, '..', 'src');
const TOKENS_CSS = path.join(SRC_DIR, 'styles', 'tokens.css');

const WRITE = process.argv.includes('--write');

/* ============================ 五套主题的定义 ============================ */

const rgb = (s) => { const m = s.match(/^#(..)(..)(..)$/); return [parseInt(m[1], 16), parseInt(m[2], 16), parseInt(m[3], 16)]; };

const THEMES = [
  {
    id: 'night', label: 'y2w 暗夜', short: '暗夜', kind: 'dark',
    desc: '纯黑背景，绿色点缀。品牌默认外观。',
    swatch: ['#000000', '#1E1E1E', '#2ADB5C'],
    ink: '#FFFFFF',        // 往"更亮"方向叠加用的基色
    shadow: '#000000',     // 阴影 / 遮罩基色
    surface: '#181818',    // surface-0..9 的基色
    panel: '#0A0A0A',      // panel-* 的基色
    explicit: {},
  },
  {
    id: 'graphite', label: 'y2w 石墨', short: '石墨', kind: 'dark',
    desc: '中性深灰替代纯黑，收敛极端对比，久看更省力。',
    swatch: ['#1B1D20', '#24272B', '#2ADB5C'],
    ink: '#FFFFFF',
    shadow: '#000000',
    surface: '#23262A',
    panel: '#1D2024',
    explicit: {
      '--y2w-bg': '#1B1D20', '--y2w-bg-elevated': '#212428', '--y2w-bg-card': '#24272B',
      '--y2w-bg-hover': '#2C3035', '--y2w-bg-input': '#2A2D31',
      '--y2w-panel-bg-solid': '#1B1D20',
      '--y2w-green-on': '#10241A',
      '--y2w-green': '#2ADB5C', '--y2w-green-light': '#6AE97A', '--y2w-green-deep': '#1FAF48',
      /* 石墨仍是深色，蓝/金沿用暗夜的色调；写出来是为了让"漏映射"检查干净，
         而不是靠"和暗夜同值所以不输出"这种隐式继承。 */
      '--y2w-blue': '#7DB7FF', '--y2w-blue-light': '#C9DCFF',
      '--y2w-gold': '#D5A84F', '--y2w-gold-light': '#F2D49A',
      '--y2w-text': '#C8CDD2', '--y2w-text-h': '#EDF0F2', '--y2w-text-muted': '#878E96',
      '--y2w-text-bright': '#E4E8EB', '--y2w-text-bright-2': '#DDE1E5', '--y2w-text-dim': '#BEC4CB',
      '--y2w-border': '#34383D', '--y2w-border-light': '#3E4348',
      '--y2w-btn-bg': '#34383D', '--y2w-btn-bg-hover': '#3E4348',
      '--y2w-danger': '#F07C76', '--y2w-warning': '#E0A954', '--y2w-info': '#9AA2AA',
      '--y2w-line-height': '1.62',
    },
  },
  {
    id: 'read', label: 'y2w 阅读', short: '阅读', kind: 'light',
    desc: '暖米纸感，降低屏幕反光，适合长时间阅读长文。',
    swatch: ['#F5F1E8', '#FDFBF6', '#197A3C'],
    ink: '#5A4B2D',        // 暖褐墨色：亮色主题里所有"叠加层/描边"都往这个方向压
    shadow: '#5A4B2D',
    surface: '#FDFBF6',
    panel: '#FDFBF6',
    explicit: {
      '--y2w-bg': '#F5F1E8', '--y2w-bg-elevated': '#EFEADF', '--y2w-bg-card': '#FDFBF6',
      '--y2w-bg-hover': '#EAE3D5', '--y2w-bg-input': '#FFFFFF',
      '--y2w-bg-inverse': '#1F1B14',
      '--y2w-glass-bg': 'rgba(255,255,255,0.55)', '--y2w-glass-bg-hover': 'rgba(255,255,255,0.72)',
      '--y2w-panel-bg-solid': '#FDFBF6',
      '--y2w-border-knock': '#E6DCC6', '--y2w-control-off': '#C9BFA8',
      '--y2w-autofill-bg': '#FFFFFF', '--y2w-autofill-text': '#3A352C',
      '--y2w-text': '#3A352C', '--y2w-text-h': '#1F1B14', '--y2w-text-muted': '#6F6759',
      '--y2w-text-dim': '#544D40', '--y2w-text-soft': '#8A8172',
      '--y2w-text-muted-2': '#7A7264', '--y2w-text-muted-3': '#877E6F',
      '--y2w-text-bright': '#2A251D', '--y2w-text-bright-2': '#322C23',
      '--y2w-text-inverse': '#FDFBF6',
      '--y2w-border': '#E2DCCC', '--y2w-border-light': '#D6CEBC',
      '--y2w-btn-bg': '#F2EDE2', '--y2w-btn-bg-hover': '#EAE3D5',
      '--y2w-green': '#197A3C', '--y2w-green-light': '#1E8A45', '--y2w-green-deep': '#145C2C',
      '--y2w-green-bright': '#145C2C', '--y2w-green-on': '#FFFFFF', '--y2w-green-hover-text': '#0F4A22',
      '--y2w-on-green': '#FFFFFF',
      '--y2w-green-text-1': '#145C2C', '--y2w-green-text-2': '#1E8A45',
      /* 绿色文字的"渐弱档"在暗夜靠降 alpha 实现（0.52 / 0.55），
         这个手法到亮色主题会失效：同一个 alpha 压在米色底上得到的是极浅的绿，
         对比度从 3.4 掉到 2.1。所以亮色主题改成实色、靠提亮来渐弱。 */
      '--y2w-green-text-3': '#3A8A59', '--y2w-green-text-dim': '#529069',
      '--y2w-green-hi-1': '#3FA862', '--y2w-green-hi-2': '#5CBB78',
      '--y2w-danger': '#C0392B', '--y2w-danger-2': '#A82F22', '--y2w-danger-light': '#B04A3C',
      '--y2w-danger-lighter': '#A8564C', '--y2w-danger-muted-text': '#9E463A',
      '--y2w-warning': '#8C5810', '--y2w-warning-2': '#9A6410',
      '--y2w-status-waiting': '#8A6A12',
      '--y2w-info': '#6F6759', '--y2w-blue': '#2A5C8F', '--y2w-blue-light': '#3D6FA8',
      '--y2w-gold': '#8A6A1E', '--y2w-gold-light': '#96742A',
      '--y2w-inset-hi-green': 'rgba(25,122,60,0.22)', '--y2w-inset-hi-green-hover': 'rgba(25,122,60,0.30)',
      '--y2w-inset-hi-danger': 'rgba(192,57,43,0.18)', '--y2w-inset-hi-danger-hover': 'rgba(192,57,43,0.26)',
      '--y2w-text-read-1': '#145C2C', '--y2w-text-read-2': 'rgba(58,53,44,0.62)',
      '--y2w-text-read-3': 'rgba(58,53,44,0.82)', '--y2w-text-read-4': '#544D40',
      '--y2w-color-scheme': 'light',
      '--y2w-font-size': '15px', '--y2w-line-height': '1.75', '--y2w-letter-spacing': '0.02em',
    },
  },
  {
    id: 'eyecare', label: 'y2w 护眼', short: '护眼', kind: 'light',
    desc: '豆沙绿淡彩底色，经典护眼配色，缓解长时间盯屏的干涩。',
    swatch: ['#E0EAE0', '#F1F7F1', '#17703A'],
    ink: '#2D462D',
    shadow: '#2D462D',
    surface: '#F1F7F1',
    panel: '#F1F7F1',
    explicit: {
      '--y2w-bg': '#E0EAE0', '--y2w-bg-elevated': '#D7E3D7', '--y2w-bg-card': '#F1F7F1',
      '--y2w-bg-hover': '#D3E0D3', '--y2w-bg-input': '#F7FBF7',
      '--y2w-bg-inverse': '#1B241B',
      '--y2w-glass-bg': 'rgba(255,255,255,0.55)', '--y2w-glass-bg-hover': 'rgba(255,255,255,0.72)',
      '--y2w-panel-bg-solid': '#F1F7F1',
      '--y2w-border-knock': '#C9DAC9', '--y2w-control-off': '#B0C4B0',
      '--y2w-autofill-bg': '#F7FBF7', '--y2w-autofill-text': '#334033',
      '--y2w-text': '#334033', '--y2w-text-h': '#1B241B', '--y2w-text-muted': '#5C6858',
      '--y2w-text-dim': '#48553F', '--y2w-text-soft': '#78856F',
      '--y2w-text-muted-2': '#69745F', '--y2w-text-muted-3': '#78836D',
      '--y2w-text-bright': '#232C23', '--y2w-text-bright-2': '#2B342B',
      '--y2w-text-inverse': '#F1F7F1',
      '--y2w-border': '#C6D6C6', '--y2w-border-light': '#B7CAB7',
      '--y2w-btn-bg': '#D5E2D5', '--y2w-btn-bg-hover': '#C9DAC9',
      '--y2w-green': '#17703A', '--y2w-green-light': '#1B8443', '--y2w-green-deep': '#125C2F',
      '--y2w-green-bright': '#125C2F', '--y2w-green-on': '#FFFFFF', '--y2w-green-hover-text': '#0C4523',
      '--y2w-on-green': '#FFFFFF',
      '--y2w-green-text-1': '#125C2F', '--y2w-green-text-2': '#1B8443',
      '--y2w-green-text-3': '#3A8355', '--y2w-green-text-dim': '#4F8C66',
      '--y2w-green-hi-1': '#2E9E52', '--y2w-green-hi-2': '#4FB26C',
      '--y2w-danger': '#B33A2E', '--y2w-danger-2': '#9C3227', '--y2w-danger-light': '#A8443A',
      '--y2w-danger-lighter': '#9E4E45', '--y2w-danger-muted-text': '#94423A',
      '--y2w-warning': '#8A5A12', '--y2w-warning-2': '#946211',
      '--y2w-status-waiting': '#836512',
      '--y2w-info': '#5C6858', '--y2w-blue': '#28587F', '--y2w-blue-light': '#3A6A99',
      '--y2w-gold': '#836619', '--y2w-gold-light': '#8E7024',
      '--y2w-inset-hi-green': 'rgba(23,112,58,0.20)', '--y2w-inset-hi-green-hover': 'rgba(23,112,58,0.28)',
      '--y2w-inset-hi-danger': 'rgba(179,58,46,0.16)', '--y2w-inset-hi-danger-hover': 'rgba(179,58,46,0.24)',
      '--y2w-text-read-1': '#125C2F', '--y2w-text-read-2': 'rgba(51,64,51,0.60)',
      '--y2w-text-read-3': 'rgba(51,64,51,0.82)', '--y2w-text-read-4': '#48553F',
      '--y2w-color-scheme': 'light',
      '--y2w-font-size': '15px', '--y2w-line-height': '1.7', '--y2w-letter-spacing': '0.015em',
    },
  },
  {
    id: 'light', label: 'y2w 亮白', short: '亮白', kind: 'light',
    desc: '中性亮色，干净无偏色。适合白天明亮环境。',
    swatch: ['#F7F8FA', '#FFFFFF', '#16803C'],
    ink: '#14181D',
    shadow: '#14181D',
    surface: '#FFFFFF',
    panel: '#FFFFFF',
    explicit: {
      '--y2w-bg': '#F7F8FA', '--y2w-bg-elevated': '#EFF1F4', '--y2w-bg-card': '#FFFFFF',
      '--y2w-bg-hover': '#EDF0F3', '--y2w-bg-input': '#FFFFFF',
      '--y2w-bg-inverse': '#14181D',
      '--y2w-glass-bg': 'rgba(255,255,255,0.70)', '--y2w-glass-bg-hover': 'rgba(255,255,255,0.90)',
      '--y2w-panel-bg-solid': '#FFFFFF',
      '--y2w-border-knock': '#E4E8ED', '--y2w-control-off': '#B4BCC6',
      '--y2w-autofill-bg': '#FFFFFF', '--y2w-autofill-text': '#3A4048',
      '--y2w-text': '#3A4048', '--y2w-text-h': '#14181D', '--y2w-text-muted': '#616A76',
      '--y2w-text-dim': '#4C545E', '--y2w-text-soft': '#7C8593',
      '--y2w-text-muted-2': '#6E7783', '--y2w-text-muted-3': '#7C8593',
      '--y2w-text-bright': '#242A31', '--y2w-text-bright-2': '#2C333B',
      '--y2w-text-inverse': '#FFFFFF',
      '--y2w-border': '#E3E6EA', '--y2w-border-light': '#D2D7DE',
      '--y2w-btn-bg': '#FFFFFF', '--y2w-btn-bg-hover': '#EDF0F3',
      '--y2w-green': '#16803C', '--y2w-green-light': '#1C9346', '--y2w-green-deep': '#0F5A2A',
      '--y2w-green-bright': '#0F5A2A', '--y2w-green-on': '#FFFFFF', '--y2w-green-hover-text': '#0A4522',
      '--y2w-on-green': '#FFFFFF',
      '--y2w-green-text-1': '#0F5A2A', '--y2w-green-text-2': '#1C9346',
      '--y2w-green-text-3': '#3B8F5B', '--y2w-green-text-dim': '#569872',
      '--y2w-green-hi-1': '#2EA455', '--y2w-green-hi-2': '#4FB771',
      '--y2w-danger': '#C43C31', '--y2w-danger-2': '#AE342A', '--y2w-danger-light': '#B34740',
      '--y2w-danger-lighter': '#AC5049', '--y2w-danger-muted-text': '#9C4A42',
      '--y2w-warning': '#8F5E14', '--y2w-warning-2': '#9A6613',
      '--y2w-status-waiting': '#896814',
      '--y2w-info': '#616A76', '--y2w-blue': '#1D5FA8', '--y2w-blue-light': '#3169A8',
      '--y2w-gold': '#8A6C1F', '--y2w-gold-light': '#8F7226',
      '--y2w-inset-hi-green': 'rgba(22,128,60,0.20)', '--y2w-inset-hi-green-hover': 'rgba(22,128,60,0.28)',
      '--y2w-inset-hi-danger': 'rgba(196,60,49,0.16)', '--y2w-inset-hi-danger-hover': 'rgba(196,60,49,0.24)',
      '--y2w-text-read-1': '#0F5A2A', '--y2w-text-read-2': 'rgba(58,64,72,0.60)',
      '--y2w-text-read-3': 'rgba(58,64,72,0.82)', '--y2w-text-read-4': '#4C545E',
      '--y2w-color-scheme': 'light',
      '--y2w-font-size': '14px', '--y2w-line-height': '1.65', '--y2w-letter-spacing': '0.01em',
    },
  },
];

/* ============================ 颜色解析 / 输出 ============================ */

function parse(v) {
  let m;
  if ((m = v.match(/^#([0-9a-f]{3})$/i))) { const h = m[1].split('').map((c) => parseInt(c + c, 16)); return { r: h[0], g: h[1], b: h[2], a: 1 }; }
  if ((m = v.match(/^#([0-9a-f]{6})$/i))) { const h = m[1].match(/../g).map((c) => parseInt(c, 16)); return { r: h[0], g: h[1], b: h[2], a: 1 }; }
  if ((m = v.match(/^rgba?\(([^)]+)\)$/i))) {
    const p = m[1].split(',').map((x) => parseFloat(x.trim()));
    if (p.length < 3 || p.some(Number.isNaN)) return null;
    return { r: p[0], g: p[1], b: p[2], a: p[3] === undefined ? 1 : p[3] };
  }
  return null;
}
const hex = (c) => '#' + [c.r, c.g, c.b].map((x) => Math.round(x).toString(16).padStart(2, '0').toUpperCase()).join('');
const out = (c) => (c.a === 1 ? hex(c) : `rgba(${Math.round(c.r)}, ${Math.round(c.g)}, ${Math.round(c.b)}, ${+c.a.toFixed(2)})`);
/* base 必须是 [r,g,b] 数组，不是 '#RRGGBB' 字符串 ——
   传字符串进来会取到 '#'、'1' 这些字符，静默算出 rgba(NaN, ...)。 */
const shift = (base, a) => ({ r: base[0], g: base[1], b: base[2], a });
const rgbArr = (s) => { const c = parse(s); return c ? [Math.round(c.r), Math.round(c.g), Math.round(c.b)] : null; };

/* ============================ 映射规则 ============================ */

/* 不透明字面量 → 主题里的对应色（键是暗夜的字面量） */
const OPAQUE = (T) => ({
  '#000000': T.bg, '#1A1A1A': T.bgElevated, '#1E1E1E': T.bgCard, '#282828': T.bgHover, '#242424': T.bgInput,
  '#0A0A0A': T.panelSolid, '#0A0D0B': T.panelSolid, '#111111': T.knock, '#333333': T.border, '#3A3A3A': T.borderLight,
  '#555555': T.controlOff,
  '#FFFFFF': T.textH, '#D9D9D6': T.text, '#E8E8E8': T.textBright, '#E0E0E0': T.textBright2,
  '#CCCCCC': T.textDim, '#AAAAAA': T.textSoft, '#999999': T.textMuted, '#777777': T.textMuted2,
  '#666666': T.textMuted3, '#303133': T.textInverse,
  '#2ADB5C': T.green, '#6AE97A': T.greenLight, '#1FAF48': T.greenDeep, '#8BF0A8': T.greenBright,
  '#CAFFD7': T.greenText1, '#BFFFCF': T.greenText2, '#06140A': T.onGreen,
  '#F56C6C': T.danger, '#EF4444': T.danger2, '#F78989': T.dangerLight, '#FFAAAA': T.dangerLighter,
  '#E99A9A': T.dangerMutedText,
  '#E6A23C': T.warning, '#F59E0B': T.warning2, '#F6C453': T.waiting,
  '#D5A84F': T.gold, '#F2D49A': T.goldLight, '#7DB7FF': T.blue, '#C9DCFF': T.blueLight,
  '#BFC9C2': T.textRead4,
});

/* 半透明底色 → 基色。键是 r,g,b，值是"取哪个基色" */
const rgbKey = (c) => `${c.r},${c.g},${c.b}`;

function mapColor(name, v, T, base) {
  const c = parse(v);
  if (!c) return null;
  const n = name.replace(/^--y2w-/, '');

  if (c.a === 1) {
    const m = base.opaque[hex(c).toUpperCase()];
    return m === undefined ? null : m;
  }

  /* ---- 半透明：先决定基色，alpha 原样保留 ---- */
  let b = null;

  /* ① 色相族：基色换成主题对应的那一档，alpha 不动。
        取 T.R.*（数组形态），不是 T.*（'#RRGGBB' 字符串形态）。 */
  const HUE = [
    ['42,219,92', T.R.green], ['245,108,108', T.R.danger], ['230,162,60', T.R.warning],
    ['245,158,11', T.R.warning2], ['153,153,153', T.R.info], ['213,168,79', T.R.gold],
    ['246,196,83', T.R.waiting], ['125,183,255', T.R.blue], ['91,138,255', T.R.blueGlow],
    ['20,105,43', T.R.greenDeep], ['20,80,35', T.R.greenDeep],
    ['15,70,30', T.R.greenDeep], ['10,50,22', T.R.greenDeep], ['20,100,40', T.R.greenDeep],
    ['115,38,38', T.R.dangerDeep],
    ['150,240,160', T.R.greenHi], ['180,245,190', T.R.greenHi],
    ['185,255,202', T.R.insetGreen], ['210,255,220', T.R.insetGreen],
    ['255,205,205', T.R.insetDanger], ['255,220,220', T.R.insetDanger],
    ['202,255,215', T.R.greenText1], ['214,224,217', T.R.textRead],
  ];
  for (const [k, col] of HUE) if (rgbKey(c) === k) { b = col; break; }
  if (b) return shift(b, c.a);

  const k = rgbKey(c);

  /* ② 白色 + 低 alpha：靠 token 名判方向 —— 这是整套规则里唯一"同名不同向"的地方 */
  if (k === '255,255,255') {
    /* 高光类：亮色主题下依然是白色（亮色主题的高光就是白） */
    if (/^(inset-hi|grad-hi)/.test(n)) return shift([255, 255, 255], c.a);
    /* text-read / green-text 已在 HUE 里处理 */
    /* 其余（bg-N / border-* / glass-border / text-w-* / text-faint|dim-2|half|disabled）：
       一律改成往墨色方向压。亮色主题下"比底色亮一点"没有意义，必须反过来。 */
    return shift(T.inkRgb, c.a);
  }

  /* ③ 黑色 + 低 alpha：阴影与遮罩，四套主题都保持"压暗" */
  if (k === '0,0,0') return shift(T.shadowRgb, c.a);

  /* ④ 浮层基色：surface-* 与 panel-* 系列 */
  if (k === '24,24,24') return shift(T.surfaceRgb, c.a);
  if (k === '10,10,10' || k === '20,20,20' || k === '8,8,8') return shift(T.panelRgb, c.a);
  if (k === '7,12,9' || k === '11,14,12' || k === '4,7,5' || k === '14,17,15' || k === '20,22,28' || k === '30,30,30') {
    return shift(T.panelRgb, c.a);
  }

  return null;
}

/* ============================ 主流程 ============================ */

const css = fs.readFileSync(TOKENS_CSS, 'utf8');
const rootStart = css.indexOf(':root');
const rootEnd = css.indexOf('\n}', rootStart);
const rootBlock = css.slice(rootStart, rootEnd);
const nightTokens = [...rootBlock.matchAll(/^\s*(--y2w-[a-z0-9-]+)\s*:\s*([^;]+);/gm)].map((m) => [m[1], m[2].trim()]);

const T_MAP = {};
for (const T of THEMES) {
  T.bg = T.explicit['--y2w-bg']; T.bgElevated = T.explicit['--y2w-bg-elevated'];
  T.bgCard = T.explicit['--y2w-bg-card']; T.bgHover = T.explicit['--y2w-bg-hover'];
  T.bgInput = T.explicit['--y2w-bg-input']; T.panelSolid = T.explicit['--y2w-panel-bg-solid'] || T.panel;
  T.knock = T.explicit['--y2w-border-knock'] || T.ink; T.controlOff = T.explicit['--y2w-control-off'] || T.ink;
  T.border = T.explicit['--y2w-border']; T.borderLight = T.explicit['--y2w-border-light'];
  T.textH = T.explicit['--y2w-text-h']; T.text = T.explicit['--y2w-text'];
  T.textBright = T.explicit['--y2w-text-bright'] || T.textH; T.textBright2 = T.explicit['--y2w-text-bright-2'] || T.textH;
  T.textDim = T.explicit['--y2w-text-dim'] || T.text; T.textSoft = T.explicit['--y2w-text-soft'] || T.text;
  T.textMuted = T.explicit['--y2w-text-muted']; T.textMuted2 = T.explicit['--y2w-text-muted-2'] || T.text;
  T.textMuted3 = T.explicit['--y2w-text-muted-3'] || T.text; T.textInverse = T.explicit['--y2w-text-inverse'] || '#FFFFFF';
  /* 暗夜没有显式覆盖，用 :root 的值兜底 */
  const nightOf = (k) => (Object.fromEntries(nightTokens)[`--y2w-${k}`] || '');
  T.green = T.explicit['--y2w-green'] || nightOf('green');
  T.greenLight = T.explicit['--y2w-green-light'] || nightOf('green-light');
  T.greenDeep = T.explicit['--y2w-green-deep'] || nightOf('green-deep');
  T.greenBright = T.explicit['--y2w-green-bright'] || T.greenLight;
  T.greenText1 = T.explicit['--y2w-green-text-1'] || T.greenDeep;
  T.greenText2 = T.explicit['--y2w-green-text-2'] || T.greenLight;
  T.greenHi = T.explicit['--y2w-green-hi-1'] || T.greenLight;
  T.onGreen = T.explicit['--y2w-on-green'] || '#FFFFFF';
  T.danger = T.explicit['--y2w-danger'] || nightOf('danger');
  T.danger2 = T.explicit['--y2w-danger-2'] || T.danger;
  T.dangerLight = T.explicit['--y2w-danger-light'] || T.danger;
  T.dangerLighter = T.explicit['--y2w-danger-lighter'] || T.danger;
  T.dangerMutedText = T.explicit['--y2w-danger-muted-text'] || T.danger;
  T.dangerDeep = T.explicit['--y2w-danger-2'] || T.danger;
  T.warning = T.explicit['--y2w-warning'] || nightOf('warning');
  T.warning2 = T.explicit['--y2w-warning-2'] || T.warning;
  T.waiting = T.explicit['--y2w-status-waiting'] || T.warning;
  T.info = T.explicit['--y2w-info'] || nightOf('info');
  T.gold = T.explicit['--y2w-gold'] || nightOf('gold');
  T.goldLight = T.explicit['--y2w-gold-light'] || T.gold;
  T.blue = T.explicit['--y2w-blue'] || nightOf('blue');
  T.blueLight = T.explicit['--y2w-blue-light'] || T.blue;
  T.blueGlow = T.blue;
  T.insetGreen = T.explicit['--y2w-inset-hi-green'] || T.greenLight;
  T.insetDanger = T.explicit['--y2w-inset-hi-danger'] || T.dangerLight;
  T.textRead = T.explicit['--y2w-text-read-2'] || T.text;
  T.textRead4 = T.explicit['--y2w-text-read-4'] || T.text;

  /* 同一个颜色要备两种形态：
       T[R.key]  = [r,g,b]      —— 给色相族换基色（shift 需要数组）
       T[key]    = '#RRGGBB'    —— 给不透明映射表（OPAQUE 查表需要字符串）
     混用会静默算出 rgba(NaN, ...)，所以这里一次性都建好。 */
  const COLOR_KEYS = ['bg', 'bgElevated', 'bgCard', 'bgHover', 'bgInput', 'panelSolid', 'knock', 'controlOff',
    'border', 'borderLight', 'textH', 'text', 'textBright', 'textBright2', 'textDim', 'textSoft',
    'textMuted', 'textMuted2', 'textMuted3', 'textInverse', 'green', 'greenLight', 'greenDeep',
    'greenBright', 'greenText1', 'greenText2', 'greenHi', 'onGreen', 'danger', 'danger2', 'dangerLight',
    'dangerLighter', 'dangerMutedText', 'dangerDeep', 'warning', 'warning2', 'waiting', 'info', 'gold',
    'goldLight', 'blue', 'blueLight', 'blueGlow', 'insetGreen', 'insetDanger', 'textRead', 'textRead4'];
  T.R = {};
  for (const k of COLOR_KEYS) {
    if (!T[k]) continue;
    const asArr = rgbArr(T[k]);
    if (!asArr) throw new Error(`${T.id}: --y2w-${k} = ${T[k]} 解析不出颜色`);
    T.R[k] = asArr;
    T[k] = hex({ r: asArr[0], g: asArr[1], b: asArr[2], a: 1 });
  }
  for (const k of ['ink', 'shadow', 'surface', 'panel']) T[k + 'Rgb'] = rgb(T[k]);
  T_MAP[T.id] = T;
}

/* 逐主题生成块 */
const results = {};
for (const T of THEMES) {
  if (T.id === 'night') continue;
  const base = { opaque: OPAQUE(T) };
  const lines = [], unmapped = [];
  for (const [name, v] of nightTokens) {
    if (T.explicit[name] !== undefined) continue;      // 显式覆盖单独输出
    const mapped = mapColor(name, v, T, base);
    if (mapped === null) {
      if (parse(v)) unmapped.push([name, v]);          // 是颜色但没规则
      continue;                                        // 非颜色（字体/时长/圆角/含 var 的复合值）→ 不输出，继承 :root
    }
    /* mapColor 有两种返回形态，必须分开走：
         - 不透明字面量命中 OPAQUE 表 → 已经是 '#RRGGBB' 字符串，直接用
         - 半透明靠规则推导 → 是 {r,g,b,a} 对象，必须过 out() 才变成 CSS 值
       把对象漏出去会写出字面量 "[object Object]"；而 parse() 解析不了它，
       审计会当成"非颜色"静默跳过，从外面看是一片假干净。 */
    lines.push(`  ${name}: ${typeof mapped === 'string' ? mapped : out(mapped)};`);
  }
  results[T.id] = { lines, unmapped, explicit: T.explicit };
}

/* ---------- 报告 ---------- */
console.log('暗夜 :root token 数:', nightTokens.length, '\n');
let bad = 0;
for (const T of THEMES) {
  if (T.id === 'night') continue;
  const r = results[T.id];
  const total = r.lines.length + Object.keys(r.explicit).length;
  console.log(`【${T.label}】派生 ${r.lines.length} 个 + 显式 ${Object.keys(r.explicit).length} 个 = ${total} 个`);
  if (r.unmapped.length) { bad += r.unmapped.length; console.log(`   !! 有颜色但没规则（${r.unmapped.length}）: ${r.unmapped.map(([n, v]) => n + '=' + v).join(', ')}`); }
  console.log('');
}
if (bad) console.log(`注意: ${bad} 处未覆盖，需要补规则或加显式覆盖\n`);

/* ---------- 审计：按主题算关键对比度 ---------- */
const lin = (x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); };
const L = (c) => 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
const over = (fg, bg) => ({ r: fg.r * fg.a + bg.r * (1 - fg.a), g: fg.g * fg.a + bg.g * (1 - fg.a), b: fg.b * fg.a + bg.b * (1 - fg.a), a: 1 });
const ratio = (a, b) => { const l1 = L(a), l2 = L(b); return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05); };

console.log('对比度审计（AA 正文 4.5 / 标题 3.0）');
console.log('─'.repeat(74));
for (const T of THEMES) {
  const get = (n) => T.explicit[n] ?? Object.fromEntries(nightTokens)[n];
  const bg = parse(get('--y2w-bg'));
  const rows = [
    ['text 正文', '--y2w-text', 4.5], ['text-h 标题', '--y2w-text-h', 3.0],
    ['text-muted 次要', '--y2w-text-muted', 4.5], ['text-dim', '--y2w-text-dim', 4.5],
    ['green 品牌', '--y2w-green', 3.0], ['danger', '--y2w-danger', 3.0],
    ['warning', '--y2w-warning', 3.0], ['info', '--y2w-info', 4.5],
  ];
  const parts = [];
  for (const [label, tok, need] of rows) {
    const c = parse(get(tok));
    if (!c) { parts.push(`${label}=?`); continue; }
    const r = ratio(c.a === 1 ? c : over(c, bg), bg);
    parts.push(`${label} ${r.toFixed(2)}${r >= need ? '' : '✗'}`);
  }
  console.log(`${T.label.padEnd(12)} ${parts.join('  ')}`);
}
console.log('─'.repeat(74));

if (WRITE) {
  for (const T of THEMES) {
    if (T.id === 'night') continue;
    const r = results[T.id];
    let block = '';   // 必须每套主题重置：放循环外会级联（石墨块里混进阅读块，最终写出 10 个块）
    block += `\n/* ============================== ${T.label} ============================== */\n`;
    block += `/* ${T.desc} */\n`;
    block += `html[data-theme="${T.id}"] {\n`;
    block += r.lines.join('\n');
    if (r.lines.length) block += '\n';
    block += `\n  /* -- 显式覆盖（语义基准色，不靠规则推导） --------------------------------- */\n`;
    for (const [k, v] of Object.entries(r.explicit)) block += `  ${k}: ${v};\n`;
    block += `}\n`;
    results[T.id].block = block;
  }
  const marker = '/* @generated-themes */';
  const head = css.split(marker)[0].replace(/\s+$/, '');
  /* 保险：切出来的 head 必须还含着完整的 :root，否则说明标记被别处引用了，
     再写下去会把 228 个基础 token 整块抹掉。 */
  if (!head.includes(':root') || !head.includes('--y2w-green:')) {
    console.error('!! 截断后的 head 里没有 :root / --y2w-green，拒绝写入（标记可能被别处引用）');
    process.exit(1);
  }
  const blocks = THEMES.filter((T) => T.id !== 'night').map((T) => results[T.id].block).join('');
  const count = (blocks.match(/^html\[data-theme/gm) || []).length;
  if (count !== 4) { console.error(`!! 生成出 ${count} 个主题块（应为 4），拒绝写入`); process.exit(1); }
  /* 每个声明的值必须真的是一个 CSS 值。防的是"对象没格式化就插值"这类事故 ——
     它写出来是 "[object Object]"，浏览器整条声明作废，而审计又解析不了它，
     会静默跳过，从外面看一切正常。 */
  const bogus = [...blocks.matchAll(/^\s*(--y2w-[a-z0-9-]+):\s*(.+);$/gm)]
    .filter(([, , v]) => /\[object|undefined|NaN|^null$/.test(v));
  if (bogus.length) {
    console.error(`!! ${bogus.length} 个值不是合法的 CSS 值，拒绝写入：`);
    for (const [, k, v] of bogus.slice(0, 10)) console.error(`     ${k}: ${v}`);
    process.exit(1);
  }
  fs.writeFileSync(TOKENS_CSS, head + '\n' + marker + '\n' + blocks);
  console.log(`\n已写入 ${TOKENS_CSS}`);
}
