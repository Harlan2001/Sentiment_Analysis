import { useEffect, useState } from 'react'
import { getStrategyExecutionResult, type StrategyExecutionResult, type StrategyStages } from '@/api/strategy'

const labels: Record<keyof StrategyStages, string> = {
  generation: '策略生成', code_review: '代码审查', sandbox: '沙箱执行',
  experimental_backtest: '实验回测', formal_backtest: '正式回测',
}
const statusNames: Record<string, string> = {
  succeeded: '成功', passed: '通过', failed: '失败', rejected: '已拒绝',
  timed_out: '超时', blocked: '受阻', not_started: '未执行',
}

export function StrategyStagesPanel({ stages, usage }: { stages: StrategyStages; usage: 'research' | 'development_test' }) {
  return <section aria-label="P7 阶段资格" className="rounded-xl border border-amber-500/30 bg-[#171e2d] p-4">
    <h2 className="text-sm text-gray-200">P7 阶段资格</h2>
    <p className="mt-2 text-xs text-amber-200">{usage === 'development_test' ? 'development_test：开发测试样本，不能用于生产或正式回测。' : '生成、审查、执行和回测分别核验；实验通过不授予正式资格。'}</p>
    <dl className="mt-4 grid gap-3 sm:grid-cols-5">{(Object.keys(labels) as (keyof StrategyStages)[]).map(key => {
      const status = key === 'formal_backtest' && usage === 'development_test' ? 'blocked' : stages[key]
      return <div key={key} className="rounded-lg border border-[#32415d] p-3" data-stage={key}>
        <dt className="text-xs text-gray-400">{labels[key]}</dt>
        <dd className={`mt-2 text-sm ${status === 'passed' || status === 'succeeded' ? 'text-emerald-300' : 'text-amber-200'}`}>{statusNames[status] || '受阻'}</dd>
      </div>
    })}</dl>
  </section>
}

export function StrategyExecutionEvidence({ attemptId }: { attemptId: string }) {
  const [result, setResult] = useState<StrategyExecutionResult | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let active = true
    setResult(null); setError('')
    void getStrategyExecutionResult(attemptId).then(value => { if (active) setResult(value) })
      .catch(reason => { if (active) setError(reason instanceof Error ? reason.message : '证据读取失败') })
    return () => { active = false }
  }, [attemptId])
  if (error) return <p role="alert">{error}</p>
  if (!result) return <p role="status">正在读取 P7 阶段证据…</p>
  const evidence = result.evidence_json
  return <div className="my-4 space-y-3" aria-label="P7 运行证据">
    <StrategyStagesPanel stages={result.assessment_json.stages} usage={evidence.usage} />
    <p className="text-xs text-gray-400">参数快照 {evidence.data_snapshot_version} · 仅展示当前用户拥有的冻结运行证据</p>
    <p className="break-all text-xs text-gray-500">策略版本 {evidence.strategy_content_hash} · 执行指纹 {evidence.execution_fingerprint}</p>
    <div className="grid gap-2 text-xs sm:grid-cols-4">{Object.entries({ prices: '交易级价格', rolls: '换月', fills: '成交', costs: '成本', slippage: '滑点', margin: '保证金', settlement: '结算' }).map(([key, label]) =>
      <div key={key} className="rounded border border-[#32415d] p-3">{label}：{evidence.proofs.some(proof => proof.kind === key) ? '已提供，仍需独立核验' : '正式证据缺失'}</div>)}</div>
  </div>
}
