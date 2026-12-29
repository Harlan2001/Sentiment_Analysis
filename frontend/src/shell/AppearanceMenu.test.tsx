import { beforeEach, describe, expect, it } from 'vitest'
import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { AppearanceMenu } from './AppearanceMenu'
import { APPEARANCE_FONT_KEY, APPEARANCE_THEME_KEY } from '@/contexts/AppearanceContext'
import { renderWithProviders } from '@/test/render'

describe('AppearanceMenu', () => {
  beforeEach(() => {
    window.localStorage.clear()
    delete document.documentElement.dataset.theme
    delete document.documentElement.dataset.themeMode
    delete document.documentElement.dataset.fontScale
  })

  it('switches among all 10 curated themes and 2 font scales with localStorage persistence', async () => {
    const user = userEvent.setup()
    renderWithProviders(<AppearanceMenu />, { withAuth: false })

    expect(document.documentElement.dataset.theme).toBe('glacier-dark')
    expect(document.documentElement.dataset.themeMode).toBe('dark')
    expect(document.documentElement.dataset.fontScale).toBe('standard')

    await user.click(screen.getByRole('button', { name: '切换主题与字号' }))

    expect(screen.getByRole('dialog', { name: '外观与字号设置' })).toBeInTheDocument()
    expect(screen.queryByText(/深色主题/)).not.toBeInTheDocument()
    expect(screen.queryByText(/浅色主题/)).not.toBeInTheDocument()
    expect(screen.getByRole('group', { name: '颜色主题选择' }).querySelectorAll('button')).toHaveLength(10)
    for (const label of [
      '冰川钴蓝',
      '黑曜琥珀',
      '松烟墨绿',
      '星夜紫檀',
      '石墨极简',
      '晨光机构白',
      '暖宣护眼',
      '青瓷烟雨',
      '北欧雪松',
      '檀香米白',
    ]) {
      expect(screen.getByText(label)).toBeInTheDocument()
    }

    await user.click(screen.getByRole('button', { name: /青瓷烟雨/ }))
    expect(document.documentElement.dataset.theme).toBe('celadon-mist')
    expect(document.documentElement.dataset.themeMode).toBe('light')
    expect(window.localStorage.getItem(APPEARANCE_THEME_KEY)).toBe('celadon-mist')
    expect(document.querySelector('meta[name="color-scheme"]')?.getAttribute('content')).toBe('light')

    await user.click(screen.getByRole('button', { name: '大字' }))
    expect(document.documentElement.dataset.fontScale).toBe('large')
    expect(window.localStorage.getItem(APPEARANCE_FONT_KEY)).toBe('large')

    await user.click(screen.getByRole('button', { name: /松烟墨绿/ }))
    expect(document.documentElement.dataset.theme).toBe('pine-night')
    expect(document.documentElement.dataset.themeMode).toBe('dark')

    await user.click(screen.getByRole('button', { name: /檀香米白/ }))
    expect(document.documentElement.dataset.theme).toBe('rosewood-ivory')
    expect(document.documentElement.dataset.themeMode).toBe('light')

    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: '外观与字号设置' })).not.toBeInTheDocument()
  })
})
