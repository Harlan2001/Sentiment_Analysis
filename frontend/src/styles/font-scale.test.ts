import fs from 'node:fs'
import path from 'node:path'
import { describe, expect, it } from 'vitest'

const SRC_ROOT = path.resolve(__dirname, '..')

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

function getScreenCss(file: string): string {
  const raw = fs.readFileSync(file, 'utf8')
  return raw.split('@media print')[0].replace(/\/\*[\s\S]*?\*\//g, '')
}

describe('Unified font-scale & legibility guard', () => {
  it('bans unscaled fixed px font-size declarations in all screen CSS files', () => {
    const offenders: string[] = []
    const fixedPxRe = /(?:^|[;{\s])font-size\s*:\s*(\d+(?:\.\d+)?)px(?:\s*!important)?\s*(?=[;}])/g

    for (const file of walk(SRC_ROOT, ['.css'])) {
      const rel = path.relative(SRC_ROOT, file)
      if (rel === path.join('styles', 'tokens.css')) continue
      const css = getScreenCss(file)
      for (const m of css.matchAll(fixedPxRe)) {
        const size = Number(m[1])
        if (size === 0) continue
        // index.css :root / :root[data-font-scale='large'] sets rem root base (14px / 15.5px)
        if (rel === 'index.css' && (size === 14 || size === 15.5)) {
          const idx = m.index ?? 0
          const ctx = css.slice(Math.max(0, idx - 140), idx)
          if (ctx.includes(':root') && !ctx.split(':root').at(-1)?.includes('}')) continue
        }
        offenders.push(`${rel}: font-size: ${m[1]}px`)
      }
    }
    expect(offenders).toEqual([])
  })

  it('bans CSS font shorthands with fixed px sizes in screen CSS', () => {
    const offenders: string[] = []
    const shorthandRe = /(?:^|[;{\s])font\s*:\s*([^;}]+)/g

    for (const file of walk(SRC_ROOT, ['.css'])) {
      const rel = path.relative(SRC_ROOT, file)
      const css = getScreenCss(file)
      for (const m of css.matchAll(shorthandRe)) {
        if (/\d+(?:\.\d+)?px/.test(m[1])) {
          offenders.push(`${rel}: font: ${m[1].trim()}`)
        }
      }
    }
    expect(offenders).toEqual([])
  })

  it('enforces a minimum 12px font-size floor across all screen CSS files', () => {
    const offenders: string[] = []
    const declRe = /(?:^|[;{\s])font-size\s*:\s*([^;}]+)/g

    for (const file of walk(SRC_ROOT, ['.css'])) {
      const rel = path.relative(SRC_ROOT, file)
      const css = getScreenCss(file)
      for (const m of css.matchAll(declRe)) {
        const val = m[1].trim()
        if (val === '0' || val === '0px') continue
        for (const px of val.matchAll(/(\d+(?:\.\d+)?)px/g)) {
          const n = Number(px[1])
          if (n > 0 && n < 12) {
            offenders.push(`${rel}: font-size: ${val}`)
          }
        }
      }
    }
    expect(offenders).toEqual([])
  })

  it('bans arbitrary Tailwind text-[Npx] font sizes outside the scaled token scale', () => {
    const offenders: string[] = []
    const arbitraryRe = /\btext-\[\d+(?:\.\d+)?px\]/g

    for (const file of walk(SRC_ROOT, ['.ts', '.tsx', '.css'])) {
      if (file.includes('.test.')) continue
      const raw = fs.readFileSync(file, 'utf8')
      const matches = [...new Set(raw.match(arbitraryRe) ?? [])]
      if (matches.length) {
        offenders.push(`${path.relative(SRC_ROOT, file)}: ${matches.join(', ')}`)
      }
    }
    expect(offenders).toEqual([])
  })

  it('bans sub-12px numeric, inline, or SVG font sizes in TS/TSX source files', () => {
    const offenders: string[] = []
    const numFsRe = /\bfontSize\s*[:=]\s*['"{]?(\d+(?:\.\d+)?)(?:px)?['"}]?/g
    const svgFsRe = /\bfont-size\s*[:=]\s*['"]?(\d+(?:\.\d+)?)(?:px)?['"]?/gi

    for (const file of walk(SRC_ROOT, ['.ts', '.tsx'])) {
      if (file.includes('.test.')) continue
      const rel = path.relative(SRC_ROOT, file)
      const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/)
      lines.forEach((line, idx) => {
        if (line.includes('font-micro-badge')) return
        const trimmed = line.trim()
        if (trimmed.startsWith('//') || trimmed.startsWith('*')) return
        for (const re of [numFsRe, svgFsRe]) {
          re.lastIndex = 0
          for (const m of line.matchAll(re)) {
            const n = Number(m[1])
            if (n > 0 && n < 12) {
              offenders.push(`${rel}:${idx + 1} (${m[0].trim()})`)
            }
          }
        }
      })
    }
    expect(offenders).toEqual([])
  })
})
