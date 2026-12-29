/**
 * 因子活跃度进度条 — Top5
 */
import React from 'react'
import type { FactorActivity } from '@/types'

interface Props {
  factors: FactorActivity[]
  onFactorClick: (factorId: number) => void
}

const FactorActivityBar: React.FC<Props> = ({ factors, onFactorClick }) => {
  const content = factors.length === 0
    ? <div className="text-center text-xs text-ink-3 py-2">暂无活跃因子数据</div>
    : factors.map((f, i) => (
        <div key={f.id} className="flex items-center gap-2 cursor-pointer hover:bg-surface rounded-md px-1 py-0.5 transition-colors -mx-1"
          onClick={() => onFactorClick(f.id)}>
          <span className="text-xs text-ink-3 w-4 text-right tabular-nums">{i + 1}</span>
          <span className="text-xs text-ink w-20 truncate" title={f.name}>{f.name}</span>
          <div className="flex-1 h-1.5 rounded-full bg-elevated overflow-hidden">
            <div className="h-full rounded-full bg-gradient-to-r from-warn to-warn transition-all duration-500"
              style={{ width: `${f.activity_score * 100}%` }}
            />
          </div>
          <span className="text-xs font-mono text-ink-2 w-9 text-right tabular-nums">
            {f.activity_score.toFixed(2)}
          </span>
        </div>
      ))

  return (
    <div className="rounded-xl bg-surface border border-line overflow-hidden">
      <div className="px-3 py-2 border-b border-line-subtle">
        <span className="text-xs font-medium text-ink-3 uppercase tracking-wide">
          今日活跃因子
        </span>
      </div>
      <div className="px-3 py-2 space-y-1.5">{content}</div>
    </div>
  )
}

export default FactorActivityBar
