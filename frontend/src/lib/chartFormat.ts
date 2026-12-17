import type { ChartUnit } from '../services/types'
import { formatCurrency, formatInteger, formatSignedPercent } from './format'

const compactCurrency = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  notation: 'compact',
  maximumFractionDigits: 1,
})
// Point labels use two decimals so neighbouring values stay distinct ($1.07M vs $1.12M).
const compactLabelCurrency = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  notation: 'compact',
  maximumFractionDigits: 2,
})
const compactNumber = new Intl.NumberFormat('en-US', {
  notation: 'compact',
  maximumFractionDigits: 1,
})

const UNIT_TEXT: Record<ChartUnit, string> = {
  percent: '%',
  integer: 'count',
  currency: 'USD',
}

/**
 * A tidy value axis: round steps from at most one step below the smallest value (so a negative
 * bar and its label have room) to at most one step above the largest, always including zero.
 */
export function niceScale(low: number, high: number, count = 5) {
  const lo = Math.min(0, low)
  const hi = Math.max(0, high)
  const raw = (hi - lo || 1) / count
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const normal = raw / magnitude
  const step = (normal <= 1 ? 1 : normal <= 2 ? 2 : normal <= 5 ? 5 : 10) * magnitude
  const min = Math.floor(lo / step) * step
  const max = Math.ceil(hi / step) * step
  const ticks: number[] = []
  for (let value = min; value <= max + step / 2; value += step) {
    ticks.push(Math.round(value / step) * step)
  }
  return { min, max, ticks }
}

/** "Revenue growth (%)": the unit always appears in the axis title. */
export const axisTitle = (label: string, unit: ChartUnit) => `${label} (${UNIT_TEXT[unit]})`

/** Short tick text for an axis. */
export function formatTick(unit: ChartUnit, value: number): string {
  if (unit === 'percent') return `${value}%`
  if (unit === 'currency') return compactCurrency.format(value)
  return compactNumber.format(value)
}

/** Exact text for a data label or a big number. */
export function formatExact(unit: ChartUnit, value: number): string {
  if (unit === 'percent') return formatSignedPercent(value)
  if (unit === 'currency') return formatCurrency(value)
  return formatInteger(value)
}

/** Compact text for labels that must fit on small screens. */
export function formatLabel(unit: ChartUnit, value: number): string {
  return unit === 'currency' ? compactLabelCurrency.format(value) : formatExact(unit, value)
}
