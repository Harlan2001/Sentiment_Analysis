/**
 * AI 市场摘要 — 默认展示 4 行，可展开
 * 显示方向标签（看涨/看跌/中性），正文去黄改浅灰、字体改白
 */
import React, { useState } from 'react'
import type { AIMarketSummaryData } from '@/types'

interface Props {
  data: AIMarketSummaryData
  onClick: () => void
}

const DIR_TAG: Record<string, { label: string; cls: string }> = {
  bullish: { label: '看涨', cls: 'bg-up/15 text-up' },
  bearish: { label: '看跌', cls: 'bg-down/15 text-down' },
  neutral: { label: '中性', cls: 'bg-elevated text-ink-2' },
}

const AIMarketSummary: React.FC<Props> = ({ data, onClick }) => {
  const [expanded, setExpanded] = useState(false)
  const tag = DIR_TAG[data.direction] || DIR_TAG.neutral

  return (
    <div className="rounded-xl bg-surface border border-line overflow-hidden cursor-pointer hover:border-line-strong transition-colors"
      onClick={onClick}>
      <div className="px-3 py-2 border-b border-line-subtle flex items-center justify-between">
        <span className="text-xs font-medium text-ink-3 uppercase tracking-wide">
          AI 市场摘要
        </span>
        <div className="flex items-center gap-1.5">
          {data.date && (
            <span className="text-xs text-ink-3">{data.date}</span>
          )}
          <span className={`px-1.5 py-0.5 rounded-full text-xs font-medium ${tag.cls}`}>
            {tag.label}
          </span>
        </div>
      </div>

      <div className="px-3 py-2">
        <div className="border-l-2 border-line-strong pl-3 bg-recessed/70 rounded-r-md py-1.5">
          <p className={`text-xs text-ink leading-relaxed whitespace-pre-line ${expanded ? '' : 'line-clamp-4'}`}>
            {data.text}
          </p>
          {data.text.length > 200 && (
            <button
              onClick={() => setExpanded(!expanded)}
              className="text-xs text-accent-link hover:underline mt-1 transition-colors"
            >
              {expanded ? '收起' : '展开'}
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

export default AIMarketSummary
