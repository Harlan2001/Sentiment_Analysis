import { describe, expect, it } from 'vitest'
import { buildResearchUrl, contextFromParams, safeReturnTo } from './researchContext'

describe('researchContext', () => {
  it('keeps explicit research dimensions and an encoded local return path', () => {
    const url = buildResearchUrl('/factor/r-3', {
      asset: 'ust', instrument: 'UST_10Y', target_metric: 'yield', horizon: '5D', version: '7',
    }, '/factors?asset=ust&scope=asset_specific')
    const parsed = new URL(url, 'https://research.local')
    expect(parsed.searchParams.get('asset')).toBe('ust')
    expect(parsed.searchParams.get('instrument')).toBe('UST_10Y')
    expect(parsed.searchParams.get('return_to')).toBe('/factors?asset=ust&scope=asset_specific')
  })

  it('rejects external, protocol-relative and unrelated return targets', () => {
    expect(safeReturnTo('https://evil.example/steal')).toBe('/factors')
    expect(safeReturnTo('//evil.example/steal')).toBe('/factors')
    expect(safeReturnTo('/admin')).toBe('/factors')
    expect(safeReturnTo('/strategy/research?attempt=3')).toBe('/strategy/research?attempt=3')
    expect(safeReturnTo('/portfolio/research-id')).toBe('/portfolio/research-id')
  })

  it('parses only supported context keys and asset values', () => {
    const params = new URLSearchParams('asset=credit&instrument=CREDIT_CURVE_ALL_10Y&horizon=20D&extra=ignored')
    expect(contextFromParams(params)).toEqual({
      asset: 'credit', instrument: 'CREDIT_CURVE_ALL_10Y', target_metric: undefined,
      horizon: '20D', as_of: undefined, data_cutoff: undefined, version: undefined, snapshot: undefined,
    })
  })
})
