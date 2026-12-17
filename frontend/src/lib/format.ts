import type { ResultColumn, ResultValue } from '../services/types'

const currency = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 0,
})
const integer = new Intl.NumberFormat('en-US')

export const formatCurrency = (value: number) => currency.format(value)
export const formatInteger = (value: number) => integer.format(value)

/** "+31.4%", "−1.5%" (true minus sign) so direction never depends on colour. */
export function formatSignedPercent(value: number): string {
  const sign = value > 0 ? '+' : value < 0 ? '−' : ''
  return `${sign}${Math.abs(value).toFixed(1)}%`
}

export function formatDuration(ms: number): string {
  return ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`
}

export function formatCell(value: ResultValue, kind: ResultColumn['kind']): string {
  if (value === null) return '—'
  if (typeof value === 'string') return value
  if (kind === 'currency') return formatCurrency(value)
  if (kind === 'percent') return formatSignedPercent(value)
  return formatInteger(value)
}
