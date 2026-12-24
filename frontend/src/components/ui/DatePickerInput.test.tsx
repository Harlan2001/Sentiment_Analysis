import { useState } from 'react'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DatePickerInput } from './DatePickerInput'

function Harness({ initial = '2026-12-11', min, max }: { initial?: string; min?: string; max?: string }) {
  const [val, setVal] = useState(initial)
  return (
    <div>
      <DatePickerInput label="指标日期" aria-label="指标日期" value={val} onChange={setVal} min={min} max={max} />
      <output data-testid="date-value">{val}</output>
    </div>
  )
}

describe('DatePickerInput', () => {
  it('opens calendar popover, picks a date, and closes on selection', async () => {
    const user = userEvent.setup()
    render(<Harness initial="2026-12-11" />)

    const input = screen.getByLabelText('指标日期')
    await user.click(input)

    const dialog = screen.getByRole('dialog', { name: '选择日期' })
    expect(dialog).toBeInTheDocument()
    expect(dialog).toHaveTextContent('2026年 12月')

    await user.click(screen.getByRole('button', { name: '15' }))
    expect(screen.getByTestId('date-value')).toHaveTextContent('2026-12-15')
    expect(screen.queryByRole('dialog', { name: '选择日期' })).not.toBeInTheDocument()
  })

  it('navigates months, clears value, and supports Escape dismiss', async () => {
    const user = userEvent.setup()
    render(<Harness initial="2026-12-11" />)

    await user.click(screen.getByLabelText('指标日期'))
    await user.click(screen.getByRole('button', { name: '下个月' }))
    expect(screen.getByRole('dialog', { name: '选择日期' })).toHaveTextContent('2027年 1月')

    await user.click(screen.getByRole('button', { name: '清除' }))
    expect(screen.getByTestId('date-value')).toHaveTextContent('')
    expect(screen.queryByRole('dialog', { name: '选择日期' })).not.toBeInTheDocument()

    await user.click(screen.getByLabelText('指标日期'))
    expect(screen.getByRole('dialog', { name: '选择日期' })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog', { name: '选择日期' })).not.toBeInTheDocument()
  })

  it('respects min/max bounds and direct text change events', async () => {
    const onChange = vi.fn()
    const user = userEvent.setup()
    render(<DatePickerInput aria-label="开始日期" value="2026-12-10" onChange={onChange} min="2026-12-05" max="2026-12-20" />)

    const input = screen.getByLabelText('开始日期')
    fireEvent.change(input, { target: { value: '2026-12-12' } })
    expect(onChange).toHaveBeenCalledWith('2026-12-12')

    await user.click(input)
    expect(screen.getByRole('button', { name: '25' })).toBeDisabled()
    expect(screen.getByRole('button', { name: '15' })).not.toBeDisabled()
  })

  it('closes popover when focus moves to another form control and keeps label unambiguous', async () => {
    const user = userEvent.setup()
    render(
      <div>
        <DatePickerInput label="指标日期" aria-label="指标日期" value="2026-12-10" onChange={() => {}} />
        <input aria-label="目标久期" />
      </div>,
    )

    const dateInput = screen.getByLabelText('指标日期')
    await user.click(dateInput)
    expect(screen.getByRole('dialog', { name: '选择日期' })).toBeInTheDocument()

    await user.tab()
    expect(screen.getByLabelText('目标久期')).toHaveFocus()
    expect(screen.queryByRole('dialog', { name: '选择日期' })).not.toBeInTheDocument()
  })
})
