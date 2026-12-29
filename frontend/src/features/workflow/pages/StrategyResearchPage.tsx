import { useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { ResearchContextBar } from '@/features/market/components/ResearchContextBar'
import { StrategyExecutionEvidence } from '../components/strategy/StrategyStagesPanel'

export function StrategyResearchPage() {
  const [params, setParams] = useSearchParams()
  const attemptId = params.get('attempt') || ''
  const [input, setInput] = useState(attemptId)
  return <main className="mx-auto max-w-6xl space-y-4 p-6">
    <h1 className="text-xl text-ink">策略研究执行证据</h1>
    <ResearchContextBar />
    <p className="text-sm text-ink-2">查看已保存的阶段状态与证据。正式交易级证据不足时保持受阻；本页不会启动策略执行或付费服务。</p>
    <form className="flex gap-2" onSubmit={event => { event.preventDefault(); if (input.trim()) setParams(current => { const next = new URLSearchParams(current); next.set('attempt', input.trim()); return next }) }}>
      <input aria-label="研究运行 ID" value={input} onChange={event => setInput(event.target.value)} className="min-w-0 flex-1 rounded border border-line-strong bg-recessed px-3 py-2 text-sm" />
      <button type="submit" disabled={!input.trim()} className="rounded border border-line-strong px-4 py-2 text-sm">查看运行</button>
    </form>
    {attemptId ? <StrategyExecutionEvidence attemptId={attemptId} /> : <p role="status">请选择已保存的研究运行查看五阶段资格。</p>}
  </main>
}
