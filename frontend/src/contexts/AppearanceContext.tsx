import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

export type ThemeId =
  | 'glacier-dark'
  | 'obsidian-amber'
  | 'pine-night'
  | 'nordic-plum'
  | 'graphite-mono'
  | 'porcelain-light'
  | 'paper-light'
  | 'celadon-mist'
  | 'nord-frost'
  | 'rosewood-ivory'
export type FontScaleId = 'standard' | 'large'
export type ThemeMode = 'dark' | 'light'

export interface ThemeMeta {
  id: ThemeId
  name: string
  mode: ThemeMode
  modeLabel: '深色' | '浅色'
  description: string
  swatches: [string, string, string]
}

export const THEME_LIST: readonly ThemeMeta[] = [
  {
    id: 'glacier-dark',
    name: '冰川钴蓝',
    mode: 'dark',
    modeLabel: '深色',
    description: '冷石板深蓝 · 沉稳耐看',
    swatches: ['#10141d', '#19202e', '#5b8def'],
  },
  {
    id: 'obsidian-amber',
    name: '黑曜琥珀',
    mode: 'dark',
    modeLabel: '深色',
    description: '哑光炭黑 · 香槟古铜金',
    swatches: ['#121316', '#1b1d22', '#d0a058'],
  },
  {
    id: 'pine-night',
    name: '松烟墨绿',
    mode: 'dark',
    modeLabel: '深色',
    description: '深夜松林 · 玉松青护眼',
    swatches: ['#0f1615', '#182321', '#4db397'],
  },
  {
    id: 'nordic-plum',
    name: '星夜紫檀',
    mode: 'dark',
    modeLabel: '深色',
    description: '幽暗靛紫 · 丁香雾紫',
    swatches: ['#13121c', '#1d1b2a', '#9b87e8'],
  },
  {
    id: 'graphite-mono',
    name: '石墨极简',
    mode: 'dark',
    modeLabel: '深色',
    description: '中性炭灰 · 零色相干扰',
    swatches: ['#121315', '#1c1e21', '#c8ced8'],
  },
  {
    id: 'porcelain-light',
    name: '晨光机构白',
    mode: 'light',
    modeLabel: '浅色',
    description: '柔灰白底 · 机构研报风',
    swatches: ['#f5f6f8', '#ffffff', '#2f5db8'],
  },
  {
    id: 'paper-light',
    name: '暖宣护眼',
    mode: 'light',
    modeLabel: '浅色',
    description: '宣纸暖底 · 松墨青主色',
    swatches: ['#f4f1ea', '#fcfaf5', '#2b655b'],
  },
  {
    id: 'celadon-mist',
    name: '青瓷烟雨',
    mode: 'light',
    modeLabel: '浅色',
    description: '汝窑天青 · 釉下湖青',
    swatches: ['#eff4f3', '#f9fcfb', '#24727a'],
  },
  {
    id: 'nord-frost',
    name: '北欧雪松',
    mode: 'light',
    modeLabel: '浅色',
    description: '冰川蓝灰 · 峡湾深蓝',
    swatches: ['#f0f4f8', '#fbfdff', '#2b608a'],
  },
  {
    id: 'rosewood-ivory',
    name: '檀香米白',
    mode: 'light',
    modeLabel: '浅色',
    description: '象牙暖底 · 绛紫檀刊物风',
    swatches: ['#f6f2ef', '#fdfbf9', '#874b60'],
  },
] as const

export const APPEARANCE_THEME_KEY = 'bondsense.appearance.theme'
export const APPEARANCE_FONT_KEY = 'bondsense.appearance.fontScale'
export const DEFAULT_THEME_ID: ThemeId = 'glacier-dark'
export const DEFAULT_FONT_SCALE: FontScaleId = 'standard'

const VALID_THEME_IDS = new Set<string>(THEME_LIST.map((item) => item.id))

export function isThemeId(value: unknown): value is ThemeId {
  return typeof value === 'string' && VALID_THEME_IDS.has(value)
}

export function isFontScaleId(value: unknown): value is FontScaleId {
  return value === 'standard' || value === 'large'
}

export function getThemeMeta(theme: ThemeId): ThemeMeta {
  return THEME_LIST.find((item) => item.id === theme) ?? THEME_LIST[0]
}

function readStoredTheme(): ThemeId {
  try {
    const raw = window.localStorage.getItem(APPEARANCE_THEME_KEY)
    return isThemeId(raw) ? raw : DEFAULT_THEME_ID
  } catch {
    return DEFAULT_THEME_ID
  }
}

function readStoredFontScale(): FontScaleId {
  try {
    const raw = window.localStorage.getItem(APPEARANCE_FONT_KEY)
    return isFontScaleId(raw) ? raw : DEFAULT_FONT_SCALE
  } catch {
    return DEFAULT_FONT_SCALE
  }
}

export function applyAppearanceToDocument(theme: ThemeId, fontScale: FontScaleId) {
  if (typeof document === 'undefined') return
  const meta = getThemeMeta(theme)
  const root = document.documentElement
  root.dataset.theme = theme
  root.dataset.themeMode = meta.mode
  root.dataset.fontScale = fontScale
  let schemeMeta = document.querySelector('meta[name="color-scheme"]')
  if (!schemeMeta && document.head) {
    schemeMeta = document.createElement('meta')
    schemeMeta.setAttribute('name', 'color-scheme')
    document.head.appendChild(schemeMeta)
  }
  if (schemeMeta) {
    schemeMeta.setAttribute('content', meta.mode)
  }
}

export interface ChartThemePalette {
  mode: ThemeMode
  canvasBg: string
  recessedBg: string
  surfaceBg: string
  text: string
  muted: string
  axisLabel: string
  onAccent: string
  splitLine: string
  axisLine: string
  tooltipBg: string
  tooltipBorder: string
  tooltipText: string
  accent: string
  secondary: string
  up: string
  down: string
  watermarkPrimary: string
  watermarkSecondary: string
  series: readonly [string, string, string, string, string, string]
  axisFontSize: number
  legendFontSize: number
  tooltipFontSize: number
}

const CHART_PALETTES: Record<ThemeId, Omit<ChartThemePalette, 'axisFontSize' | 'legendFontSize' | 'tooltipFontSize'>> = {
  'glacier-dark': {
    mode: 'dark',
    canvasBg: '#10141d',
    recessedBg: '#141a25',
    surfaceBg: '#19202e',
    text: '#edf2fa',
    muted: '#aebcd2',
    axisLabel: '#93a4be',
    onAccent: '#ffffff',
    splitLine: '#263146',
    axisLine: '#32405a',
    tooltipBg: 'rgba(20, 26, 37, 0.96)',
    tooltipBorder: '#3e4e6b',
    tooltipText: '#edf2fa',
    accent: '#5b8def',
    secondary: '#d4a962',
    up: '#e57c7c',
    down: '#62bc96',
    watermarkPrimary: 'rgba(220,230,248,0.032)',
    watermarkSecondary: 'rgba(220,230,248,0.022)',
    series: ['#5b8def', '#58b8a4', '#d4a962', '#a88beb', '#e57c7c', '#69b4d8'],
  },
  'porcelain-light': {
    mode: 'light',
    canvasBg: '#f5f6f8',
    recessedBg: '#f1f3f6',
    surfaceBg: '#ffffff',
    text: '#181f2c',
    muted: '#4e5a6d',
    axisLabel: '#5a6679',
    onAccent: '#ffffff',
    splitLine: '#e6eaf0',
    axisLine: '#d0d7e2',
    tooltipBg: 'rgba(255, 255, 255, 0.97)',
    tooltipBorder: '#d0d7e2',
    tooltipText: '#181f2c',
    accent: '#2f5db8',
    secondary: '#c28538',
    up: '#c93b3b',
    down: '#1d7c4d',
    watermarkPrimary: 'rgba(24,31,44,0.036)',
    watermarkSecondary: 'rgba(24,31,44,0.024)',
    series: ['#2f5db8', '#1d8a73', '#c28538', '#7559c2', '#c94545', '#2a85a8'],
  },
  'paper-light': {
    mode: 'light',
    canvasBg: '#f4f1ea',
    recessedBg: '#efeae0',
    surfaceBg: '#fcfaf5',
    text: '#26231e',
    muted: '#575148',
    axisLabel: '#665f55',
    onAccent: '#ffffff',
    splitLine: '#e5dfd3',
    axisLine: '#d3cab9',
    tooltipBg: 'rgba(252, 250, 245, 0.98)',
    tooltipBorder: '#cfc6b5',
    tooltipText: '#26231e',
    accent: '#2b655b',
    secondary: '#b37435',
    up: '#b93830',
    down: '#29724e',
    watermarkPrimary: 'rgba(38,35,30,0.036)',
    watermarkSecondary: 'rgba(38,35,30,0.024)',
    series: ['#2b655b', '#b37435', '#4c6d8c', '#8f5578', '#b8483c', '#6c7d47'],
  },
  'obsidian-amber': {
    mode: 'dark',
    canvasBg: '#121316',
    recessedBg: '#16181c',
    surfaceBg: '#1b1d22',
    text: '#eeeef0',
    muted: '#b6b9c2',
    axisLabel: '#9ca0ac',
    onAccent: '#1a140b',
    splitLine: '#292d36',
    axisLine: '#3a3f4a',
    tooltipBg: 'rgba(22, 24, 28, 0.97)',
    tooltipBorder: '#4a473f',
    tooltipText: '#eeeef0',
    accent: '#d0a058',
    secondary: '#6e96cc',
    up: '#e57c7c',
    down: '#62bc96',
    watermarkPrimary: 'rgba(238,238,240,0.03)',
    watermarkSecondary: 'rgba(238,238,240,0.02)',
    series: ['#d0a058', '#6e96cc', '#5fb08f', '#c7808a', '#a98cc9', '#c97e57'],
  },
  'pine-night': {
    mode: 'dark',
    canvasBg: '#0f1615',
    recessedBg: '#141d1c',
    surfaceBg: '#182321',
    text: '#ebf3f1',
    muted: '#abc1bc',
    axisLabel: '#849c97',
    onAccent: '#0b1a16',
    splitLine: '#202e2c',
    axisLine: '#2b3d3a',
    tooltipBg: 'rgba(20, 29, 28, 0.97)',
    tooltipBorder: '#3e5752',
    tooltipText: '#ebf3f1',
    accent: '#4db397',
    secondary: '#d4a65e',
    up: '#df7c7c',
    down: '#62c098',
    watermarkPrimary: 'rgba(235,243,241,0.03)',
    watermarkSecondary: 'rgba(235,243,241,0.02)',
    series: ['#4db397', '#6da2d8', '#d4a65e', '#b191d9', '#df7c7c', '#6ec1c9'],
  },
  'nordic-plum': {
    mode: 'dark',
    canvasBg: '#13121c',
    recessedBg: '#181724',
    surfaceBg: '#1d1b2a',
    text: '#f0eff8',
    muted: '#b9b6d0',
    axisLabel: '#8f8baa',
    onAccent: '#141024',
    splitLine: '#272538',
    axisLine: '#333049',
    tooltipBg: 'rgba(24, 23, 36, 0.97)',
    tooltipBorder: '#494566',
    tooltipText: '#f0eff8',
    accent: '#9b87e8',
    secondary: '#d6a568',
    up: '#e47e8e',
    down: '#62bca0',
    watermarkPrimary: 'rgba(240,239,248,0.03)',
    watermarkSecondary: 'rgba(240,239,248,0.02)',
    series: ['#9b87e8', '#5cb8a8', '#d6a568', '#6e9de8', '#e07b8a', '#7ab8d8'],
  },
  'graphite-mono': {
    mode: 'dark',
    canvasBg: '#121315',
    recessedBg: '#17181b',
    surfaceBg: '#1c1e21',
    text: '#eff0f2',
    muted: '#b5b8be',
    axisLabel: '#8a8e96',
    onAccent: '#141619',
    splitLine: '#25272b',
    axisLine: '#31343a',
    tooltipBg: 'rgba(23, 24, 27, 0.97)',
    tooltipBorder: '#474b53',
    tooltipText: '#eff0f2',
    accent: '#c8ced8',
    secondary: '#cca162',
    up: '#e27b7b',
    down: '#60ba95',
    watermarkPrimary: 'rgba(239,240,242,0.03)',
    watermarkSecondary: 'rgba(239,240,242,0.02)',
    series: ['#9eaab8', '#689cd2', '#5fb095', '#cca162', '#c88088', '#a08ec4'],
  },
  'celadon-mist': {
    mode: 'light',
    canvasBg: '#eff4f3',
    recessedBg: '#e8f0ee',
    surfaceBg: '#f9fcfb',
    text: '#182727',
    muted: '#475f5e',
    axisLabel: '#68807e',
    onAccent: '#ffffff',
    splitLine: '#dde7e5',
    axisLine: '#cfdcd9',
    tooltipBg: 'rgba(249, 252, 251, 0.98)',
    tooltipBorder: '#a9bdb9',
    tooltipText: '#182727',
    accent: '#24727a',
    secondary: '#b87d35',
    up: '#c23b38',
    down: '#227c54',
    watermarkPrimary: 'rgba(24,39,39,0.034)',
    watermarkSecondary: 'rgba(24,39,39,0.022)',
    series: ['#24727a', '#3c6eb0', '#b87d35', '#7b61ad', '#bf4545', '#4c8c64'],
  },
  'nord-frost': {
    mode: 'light',
    canvasBg: '#f0f4f8',
    recessedBg: '#eaf0f6',
    surfaceBg: '#fbfdff',
    text: '#182330',
    muted: '#495b70',
    axisLabel: '#697b90',
    onAccent: '#ffffff',
    splitLine: '#e0e8f0',
    axisLine: '#d1dce8',
    tooltipBg: 'rgba(251, 253, 255, 0.98)',
    tooltipBorder: '#abbcce',
    tooltipText: '#182330',
    accent: '#2b608a',
    secondary: '#b57b38',
    up: '#c43a3e',
    down: '#227a56',
    watermarkPrimary: 'rgba(24,35,48,0.034)',
    watermarkSecondary: 'rgba(24,35,48,0.022)',
    series: ['#2b608a', '#2c8279', '#b57b38', '#6d5ea8', '#bf4448', '#3c85a6'],
  },
  'rosewood-ivory': {
    mode: 'light',
    canvasBg: '#f6f2ef',
    recessedBg: '#f0e9e5',
    surfaceBg: '#fdfbf9',
    text: '#292123',
    muted: '#5d4f52',
    axisLabel: '#7e6f72',
    onAccent: '#ffffff',
    splitLine: '#e9e2dd',
    axisLine: '#ded5cf',
    tooltipBg: 'rgba(253, 251, 249, 0.98)',
    tooltipBorder: '#c0b2ab',
    tooltipText: '#292123',
    accent: '#874b60',
    secondary: '#a87038',
    up: '#b83a3a',
    down: '#2c7452',
    watermarkPrimary: 'rgba(41,33,35,0.034)',
    watermarkSecondary: 'rgba(41,33,35,0.022)',
    series: ['#874b60', '#3d6f82', '#a87038', '#567a5c', '#b84242', '#705d96'],
  },
}

interface AppearanceContextValue {
  theme: ThemeId
  themeMeta: ThemeMeta
  fontScale: FontScaleId
  setTheme: (theme: ThemeId) => void
  setFontScale: (scale: FontScaleId) => void
  chartTheme: ChartThemePalette
}

function buildChartTheme(theme: ThemeId, fontScale: FontScaleId): ChartThemePalette {
  const base = CHART_PALETTES[theme] ?? CHART_PALETTES[DEFAULT_THEME_ID]
  const boost = fontScale === 'large' ? 2 : 0
  return {
    ...base,
    axisFontSize: Math.round(12.5 + boost),
    legendFontSize: Math.round(13 + boost),
    tooltipFontSize: Math.round(13 + boost),
  }
}

const FALLBACK_CONTEXT: AppearanceContextValue = {
  theme: DEFAULT_THEME_ID,
  themeMeta: THEME_LIST[0],
  fontScale: DEFAULT_FONT_SCALE,
  setTheme: () => {},
  setFontScale: () => {},
  chartTheme: buildChartTheme(DEFAULT_THEME_ID, DEFAULT_FONT_SCALE),
}

const AppearanceContext = createContext<AppearanceContextValue>(FALLBACK_CONTEXT)

export function AppearanceProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemeId>(() => readStoredTheme())
  const [fontScale, setFontScaleState] = useState<FontScaleId>(() => readStoredFontScale())

  useEffect(() => {
    applyAppearanceToDocument(theme, fontScale)
  }, [theme, fontScale])

  useEffect(() => {
    const onStorage = (event: StorageEvent) => {
      if (event.key === APPEARANCE_THEME_KEY) {
        setThemeState(isThemeId(event.newValue) ? event.newValue : DEFAULT_THEME_ID)
      }
      if (event.key === APPEARANCE_FONT_KEY) {
        setFontScaleState(isFontScaleId(event.newValue) ? event.newValue : DEFAULT_FONT_SCALE)
      }
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  const setTheme = useCallback((next: ThemeId) => {
    setThemeState(next)
    try {
      window.localStorage.setItem(APPEARANCE_THEME_KEY, next)
    } catch {
      // 浏览器禁用本地存储时仍保留当次页面内切换生效
    }
  }, [])

  const setFontScale = useCallback((next: FontScaleId) => {
    setFontScaleState(next)
    try {
      window.localStorage.setItem(APPEARANCE_FONT_KEY, next)
    } catch {
      // 同上
    }
  }, [])

  const value = useMemo<AppearanceContextValue>(() => ({
    theme,
    themeMeta: getThemeMeta(theme),
    fontScale,
    setTheme,
    setFontScale,
    chartTheme: buildChartTheme(theme, fontScale),
  }), [theme, fontScale, setTheme, setFontScale])

  return <AppearanceContext.Provider value={value}>{children}</AppearanceContext.Provider>
}

export function useAppearance(): AppearanceContextValue {
  return useContext(AppearanceContext)
}

export function useChartTheme(): ChartThemePalette {
  return useContext(AppearanceContext).chartTheme
}
