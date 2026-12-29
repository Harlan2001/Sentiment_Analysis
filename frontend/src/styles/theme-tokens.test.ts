import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'

const SRC_ROOT = path.resolve(__dirname, '..')

// 唯一允许定义具体主题色值的文件：
// - styles/tokens.css（CSS 主题单一数据源）
// - contexts/AppearanceContext.tsx（JS/Canvas 图表主题单一数据源）
// - styles/theme-palettes.css（外观菜单壳层，禁止 !important 覆写与硬编码色值）
// - components/ECharts.tsx（向后兼容旧色值归一化映射）
const CSS_TOKEN_SOURCES = new Set(['tokens.css'])
const TS_TOKEN_SOURCES = new Set(['AppearanceContext.tsx', 'ECharts.tsx'])

const ANY_HEX_COLOR = /#(?:[0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b/g
const ANY_MODERN_COLOR_FN = /\b(?:hsla?|oklch|oklab|hwb|lab|lch)\([^)]+\)/gi
const ANY_RGBA_COLOR = /rgba?\([^)]+\)/gi
const RAW_TAILWIND_COLOR_CLASS =
  /(?<![\w-])(?:[a-z]+:)*(?:bg|text|border(?:-[tblrxy])?|ring|divide|from|to|via|fill|stroke|shadow|accent|outline)-(?:(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|white|black)(?:-\d{2,3})?(?:\/\d+)?|\[(?:#|rgba?|hsla?)[^\]]+\])(?![\w-])/g
const NAMED_CSS_VISUAL_COLOR =
  /(?:^|[;{]\s*)(?:color|background(?:-color)?|border(?:-(?:top|right|bottom|left))?-color|outline-color|fill|stroke)\s*:\s*[^;{}]*\b(white|black|red|green|blue|gray|grey|orange|yellow|purple|pink|cyan|magenta|navy|teal|gold|silver|crimson|coral|maroon|olive|lime|aqua|fuchsia|indigo|violet|brown|beige|ivory|wheat|tan|lightgray|darkgray|dimgray|slategray)\b/gi
// 排除 SVG <mask> 的 stop-color="white"（透明度遮罩通道，非显示色）
const NAMED_JS_VISUAL_COLOR =
  /(?<![a-z-])(?:color|background|backgroundColor|borderColor|fill|stroke)\s*[:=]\s*['"](white|black|red|green|blue|gray|grey|orange|yellow|purple|pink|cyan|navy|teal|gold|silver)['"]/gi

function walk(dir: string, exts: string[]): string[] {
  const results: string[] = []
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name)
    if (entry.isDirectory()) {
      results.push(...walk(full, exts))
    } else if (exts.some((ext) => entry.name.endsWith(ext))) {
      results.push(full)
    }
  }
  return results
}

function stripJsComments(raw: string): string {
  return raw.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:\\])\/\/.*/g, '$1')
}

describe('Zero hardcoded colors — airtight single-source theme guard', () => {
  it('bans #hex, hsl/oklch, named colors, heavy dark shadows, colored rgba, and raw Tailwind @apply in every CSS file outside tokens.css', () => {
    const offenders: string[] = []
    for (const file of walk(SRC_ROOT, ['.css'])) {
      if (CSS_TOKEN_SOURCES.has(path.basename(file))) continue
      const raw = fs.readFileSync(file, 'utf8')
      const screenCss = raw.split('@media print')[0].replace(/\/\*[\s\S]*?\*\//g, '')
      const hexMatches = screenCss.match(ANY_HEX_COLOR) ?? []
      const fnMatches = screenCss.match(ANY_MODERN_COLOR_FN) ?? []
      const rgbaMatches = screenCss.match(ANY_RGBA_COLOR) ?? []
      const namedMatches = screenCss.match(NAMED_CSS_VISUAL_COLOR) ?? []
      const applyLines = screenCss.match(/@apply[^;]+;/g) ?? []
      const applyTailwindMatches = applyLines.flatMap((line) => line.match(RAW_TAILWIND_COLOR_CLASS) ?? [])
      const all = [...new Set([...hexMatches, ...fnMatches, ...rgbaMatches, ...namedMatches, ...applyTailwindMatches])]
      if (all.length) {
        offenders.push(`${path.relative(SRC_ROOT, file)}: ${all.join(', ')}`)
      }
    }
    expect(offenders).toEqual([])
  })

  it('bans #hex, hsl/oklch, rgb/rgba, and named visual colors in every non-test TS/TSX file', () => {
    const offenders: string[] = []
    for (const file of walk(SRC_ROOT, ['.ts', '.tsx'])) {
      if (file.includes('.test.')) continue
      if (TS_TOKEN_SOURCES.has(path.basename(file))) continue
      const clean = stripJsComments(fs.readFileSync(file, 'utf8'))
      const hexMatches = clean.match(ANY_HEX_COLOR) ?? []
      const fnMatches = clean.match(ANY_MODERN_COLOR_FN) ?? []
      const rgbaMatches = clean.match(ANY_RGBA_COLOR) ?? []
      const namedMatches = clean.match(NAMED_JS_VISUAL_COLOR) ?? []
      const all = [...new Set([...hexMatches, ...fnMatches, ...rgbaMatches, ...namedMatches])]
      if (all.length) {
        offenders.push(`${path.relative(SRC_ROOT, file)}: ${all.join(', ')}`)
      }
    }
    expect(offenders).toEqual([])
  })

  it('bans all raw Tailwind color classes and arbitrary color classes in every non-test TSX file', () => {
    const offenders: string[] = []
    for (const file of walk(SRC_ROOT, ['.tsx'])) {
      if (file.includes('.test.')) continue
      if (TS_TOKEN_SOURCES.has(path.basename(file))) continue
      const clean = stripJsComments(fs.readFileSync(file, 'utf8'))
      const matches = [...new Set(clean.match(RAW_TAILWIND_COLOR_CLASS) ?? [])]
      if (matches.length) {
        offenders.push(`${path.relative(SRC_ROOT, file)}: ${matches.join(', ')}`)
      }
    }
    expect(offenders).toEqual([])
  })

  it('keeps theme-palettes.css free of !important theme override hacks', () => {
    const paletteCss = fs
      .readFileSync(path.join(SRC_ROOT, 'styles', 'theme-palettes.css'), 'utf8')
      .replace(/\/\*[\s\S]*?\*\//g, '')
    expect(paletteCss).not.toMatch(/!important/i)
    expect(paletteCss).not.toMatch(/data-theme-mode=['"]light['"]/i)
  })

  it('has zero undefined semantic color CSS variable references across CSS files', () => {
    const defined = new Set<string>(['--w'])
    for (const file of walk(SRC_ROOT, ['.css'])) {
      const raw = fs.readFileSync(file, 'utf8')
      for (const m of raw.matchAll(/(--[a-zA-Z0-9-]+)\s*:/g)) {
        defined.add(m[1])
      }
    }
    const offenders: string[] = []
    for (const file of walk(SRC_ROOT, ['.css'])) {
      const raw = fs.readFileSync(file, 'utf8').replace(/\/\*[\s\S]*?\*\//g, '')
      for (const m of raw.matchAll(/var\(\s*(--[a-zA-Z0-9-]+)/g)) {
        if (!defined.has(m[1])) {
          offenders.push(`${path.relative(SRC_ROOT, file)}: ${m[1]}`)
        }
      }
    }
    expect(offenders).toEqual([])
  })
})
