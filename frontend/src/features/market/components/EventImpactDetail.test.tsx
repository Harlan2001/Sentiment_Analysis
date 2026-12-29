import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import type { NewsItem } from '@/types'
import EventImpactDetail from './EventImpactDetail'

const news: NewsItem = {
  id: 1,
  title: 'FOMC 利率决定',
  asset_impacts: [{
    id: 9,
    asset_scope: 'ust',
    instrument_id: '2Y',
    target_metric: 'yield',
    target_direction: 'down',
    market_effect: 'bullish',
    analysis_state: 'impact_identified',
    reason: '政策利率预期下移',
    transmission_path_json: ['FOMC降息', '政策预期下移', '2Y收益率下行'],
    invalidations_json: ['通胀重新上行'],
    evidence_ids_json: [7],
    confidence: 0.85,
    data_cutoff_at: '2024-09-18T18:00:00',
  }],
  public_event: {
    id: 3,
    canonical_title: 'FOMC下调政策利率50个基点',
    event_type: 'central_bank_decision',
    fact_state: 'fact',
    summary: '已确认的政策决定。',
    event_time_precision: 'minute',
    available_at: '2024-09-18T18:00:00',
    asset_impacts: [],
    evidence: [{
      id: 7,
      evidence_type: 'news',
      source_name: 'Federal Reserve',
      content_nature: 'reported_material',
      title: 'FOMC statement',
      excerpt: '委员会决定下调目标区间。',
      available_at: '2024-09-18T18:00:00',
      source_version: 'abc123456789',
    }],
  },
}

describe('EventImpactDetail', () => {
  it('展示传导路径并可进入证据详情后返回', () => {
    render(<EventImpactDetail news={news} asset="ust" onClose={vi.fn()} />)
    expect(screen.getByText('政策利率预期下移')).toBeInTheDocument()
    expect(screen.getByText('2Y收益率下行')).toBeInTheDocument()
    const evidenceBtn = screen.getByRole('button', { name: /E7 · FOMC statement/ })
    expect(evidenceBtn).toHaveClass('w-full', 'min-w-0', 'overflow-hidden')
    fireEvent.click(evidenceBtn)
    expect(screen.getByText('委员会决定下调目标区间。')).toBeInTheDocument()
    fireEvent.click(screen.getByText('← 返回影响分析'))
    expect(screen.getByText('政策利率预期下移')).toBeInTheDocument()
  })
})
