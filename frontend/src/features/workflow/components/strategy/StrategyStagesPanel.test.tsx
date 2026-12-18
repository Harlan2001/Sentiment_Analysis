import { render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import * as api from '@/api/strategy'
import { StrategyExecutionEvidence, StrategyStagesPanel } from './StrategyStagesPanel'

afterEach(() => vi.restoreAllMocks())

const stages: api.StrategyStages = {
  generation: 'succeeded', code_review: 'passed', sandbox: 'succeeded',
  experimental_backtest: 'passed', formal_backtest: 'blocked',
}

describe('P7 independent stages and development evidence', () => {
  it('does not promote development_test even if a formal pass is incorrectly supplied', () => {
    render(<StrategyStagesPanel usage="development_test" stages={{ ...stages, formal_backtest: 'passed' }} />)
    const formal = screen.getByText('正式回测').closest('div')!
    expect(within(formal).getByText('受阻')).toBeInTheDocument()
    expect(screen.getByText(/不能用于生产或正式回测/)).toBeInTheDocument()
    expect(screen.getByText('实验回测')).toBeInTheDocument()
    expect(screen.getByText('沙箱执行')).toBeInTheDocument()
  })

  it('reads frozen evidence and shows seven missing formal evidence groups', async () => {
    const result: api.StrategyExecutionResult = {
      id: 'development_test-result', attempt_id: 'development_test-attempt', formal_result: false,
      assessment_json: { usage: 'development_test', stages, formal_status: 'blocked', experimental_status: 'passed', reasons: [] },
      evidence_json: { usage: 'development_test', strategy_content_hash: 'development-test-hash',
        execution_fingerprint: 'development-test-input', data_snapshot_version: 'development_test-v1', proofs: [] },
    }
    const get = vi.spyOn(api, 'getStrategyExecutionResult').mockResolvedValue(result)
    render(<StrategyExecutionEvidence attemptId="development_test-attempt" />)
    expect(await screen.findByText('P7 阶段资格')).toBeInTheDocument()
    expect(screen.getByText(/development_test-v1/)).toBeInTheDocument()
    expect(screen.getAllByText(/正式证据缺失/)).toHaveLength(7)
    expect(get).toHaveBeenCalledWith('development_test-attempt')
  })

  it('keeps failed execution and missing access explicit', async () => {
    const get = vi.spyOn(api, 'getStrategyExecutionResult').mockRejectedValue(new Error('无权访问运行证据'))
    render(<StrategyExecutionEvidence attemptId="other-user-attempt" />)
    expect(await screen.findByRole('alert')).toHaveTextContent('无权访问运行证据')
    expect(get).toHaveBeenCalledTimes(1)
  })
})
