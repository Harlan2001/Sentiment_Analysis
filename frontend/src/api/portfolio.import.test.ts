import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { importPortfolioHoldings } from './portfolio'

beforeEach(() => window.localStorage.clear())
afterEach(() => vi.restoreAllMocks())

describe('portfolio CSV request contract', () => {
  it.each(['append', 'replace'] as const)('preserves CSV bytes, filename and version for %s', async (mode) => {
    const csv = 'bond_code,weight_pct\n240004,120\n'
    const file = new File([csv], 'bad.csv', { type: 'text/csv' })
    const result = { imported_count: 0, errors: [{ row: 2, field: 'weight_pct', message: '权重不能大于 100' }], portfolio: { id: 'p/1', version: 3 } }
    const fetchRequest = vi.spyOn(globalThis, 'fetch').mockResolvedValue(Response.json({ data: result }))

    expect(await importPortfolioHoldings('p/1', file, mode, 3)).toEqual(result)
    const [url, options] = fetchRequest.mock.calls[0]
    expect(url).toBe(`/sapi/portfolios/p%2F1/holdings/import?mode=${mode}&expected_version=3`)
    expect(options?.method).toBe('POST')
    expect(new Headers(options?.headers).has('Content-Type')).toBe(false)
    const body = options?.body as FormData
    expect([...body.keys()]).toEqual(['file'])
    const uploaded = body.get('file') as File
    expect(uploaded.name).toBe('bad.csv')
    expect(uploaded.type).toBe('text/csv')
    const contents = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader()
      reader.onload = () => resolve(reader.result as string)
      reader.onerror = () => reject(reader.error)
      reader.readAsText(uploaded)
    })
    expect(contents).toBe(csv)
  })
})
