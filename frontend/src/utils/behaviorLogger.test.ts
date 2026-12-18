import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

it('handles asynchronous network rejection while flushing unload telemetry', async () => {
  vi.useFakeTimers()
  vi.resetModules()
  const listener = vi.spyOn(window, 'addEventListener').mockImplementation(() => undefined)
  const fetchMock = vi.fn().mockRejectedValue(new TypeError('development_test disconnected'))
  vi.stubGlobal('fetch', fetchMock)
  vi.spyOn(console, 'log').mockImplementation(() => undefined)
  const { initBehaviorLogger, logAction } = await import('./behaviorLogger')
  initBehaviorLogger()
  logAction('test', '/returns')
  const unload = listener.mock.calls.find(([type]) => type === 'beforeunload')?.[1]
  expect(unload).toBeTypeOf('function')
  ;(unload as EventListener)(new Event('beforeunload'))
  await Promise.resolve()
  await Promise.resolve()
  expect(fetchMock).toHaveBeenCalledTimes(1)
})
