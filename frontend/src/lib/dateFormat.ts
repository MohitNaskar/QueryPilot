import type { DateFormatId, Preferences } from '../services/types'

export const BROWSER_ZONE = 'browser'

export const TIME_ZONES: ReadonlyArray<{ value: string; label: string }> = [
  { value: BROWSER_ZONE, label: 'Browser default' },
  { value: 'UTC', label: 'UTC' },
  { value: 'America/Los_Angeles', label: 'Los Angeles (US Pacific)' },
  { value: 'America/New_York', label: 'New York (US Eastern)' },
  { value: 'Europe/London', label: 'London' },
  { value: 'Europe/Berlin', label: 'Berlin' },
  { value: 'Asia/Kolkata', label: 'India (Kolkata)' },
  { value: 'Asia/Tokyo', label: 'Tokyo' },
  { value: 'Australia/Sydney', label: 'Sydney' },
]

export const DATE_FORMATS: ReadonlyArray<{ value: DateFormatId; label: string }> = [
  { value: 'medium', label: 'Month name (Dec 16, 2026, 11:34 PM)' },
  { value: 'iso', label: 'ISO (2026-12-16 23:34)' },
  { value: 'dmy', label: 'Day first (16/12/2026 23:34)' },
  { value: 'mdy', label: 'Month first (12/16/2026 11:34 PM)' },
]

export const DEFAULT_PREFERENCES: Preferences = { timeZone: BROWSER_ZONE, dateFormat: 'medium' }

const twoDigits = { year: 'numeric', month: '2-digit', day: '2-digit' } as const
const hoursMinutes24 = { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' } as const

export function formatDateTimeWith(iso: string, preferences: Preferences): string {
  const date = new Date(iso)
  const timeZone = preferences.timeZone === BROWSER_ZONE ? undefined : preferences.timeZone

  switch (preferences.dateFormat) {
    case 'iso': {
      const parts = new Intl.DateTimeFormat('en-CA', {
        ...twoDigits,
        ...hoursMinutes24,
        timeZone,
      }).formatToParts(date)
      const get = (type: string) => parts.find((part) => part.type === type)?.value ?? ''
      return `${get('year')}-${get('month')}-${get('day')} ${get('hour')}:${get('minute')}`
    }
    case 'dmy':
      return new Intl.DateTimeFormat('en-GB', { ...twoDigits, ...hoursMinutes24, timeZone })
        .format(date)
        .replace(', ', ' ')
    case 'mdy':
      return new Intl.DateTimeFormat('en-US', {
        ...twoDigits,
        hour: 'numeric',
        minute: '2-digit',
        timeZone,
      })
        .format(date)
        .replace(', ', ' ')
    default:
      return new Intl.DateTimeFormat('en-US', {
        dateStyle: 'medium',
        timeStyle: 'short',
        timeZone,
      }).format(date)
  }
}

/** Short zone name such as "UTC" or "GMT+5:30" for the given moment. */
export function zoneLabel(iso: string, preferences: Preferences): string {
  const timeZone = preferences.timeZone === BROWSER_ZONE ? undefined : preferences.timeZone
  return (
    new Intl.DateTimeFormat('en-US', { timeZone, timeZoneName: 'short' })
      .formatToParts(new Date(iso))
      .find((part) => part.type === 'timeZoneName')?.value ?? ''
  )
}
