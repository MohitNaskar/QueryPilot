import { describe, it, expect } from 'vitest'
import { mockAuthService } from '../../services/mock/mockAuthService'

// ---------------------------------------------------------------------------
// mockAuthService — requestPasswordReset

describe('mockAuthService.requestPasswordReset', () => {
  it('resolves for an active demo account without throwing', async () => {
    // The mock returns void for active accounts and unknown emails alike.
    await expect(mockAuthService.requestPasswordReset!('demo-analyst@querypilot.com')).resolves.toBeUndefined()
  })

  it('resolves for an unknown email without throwing (enumeration protection)', async () => {
    await expect(mockAuthService.requestPasswordReset!('nobody@nowhere.example')).resolves.toBeUndefined()
  })
})

// ---------------------------------------------------------------------------
// mockAuthService — resetPassword

describe('mockAuthService.resetPassword', () => {
  it('resolves for a non-empty token (mock stub accepts any non-empty token)', async () => {
    await expect(mockAuthService.resetPassword!('some-token', 'NewPassword123!')).resolves.toBeUndefined()
  })

  it('throws for an empty token', async () => {
    await expect(mockAuthService.resetPassword!('', 'NewPassword123!')).rejects.toThrow(
      'This link is invalid or has expired.',
    )
  })
})

// ---------------------------------------------------------------------------
// Token URL fragment extraction logic (mirrors the useEffect in ResetPasswordPage)

function extractTokenFromHash(hash: string): string | null {
  const match = hash.match(/[#&]token=([^&]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

describe('extractTokenFromHash', () => {
  it('extracts a token from the fragment', () => {
    expect(extractTokenFromHash('#token=abc123')).toBe('abc123')
  })

  it('handles URL-encoded tokens', () => {
    expect(extractTokenFromHash('#token=abc%2F123')).toBe('abc/123')
  })

  it('returns null when there is no token', () => {
    expect(extractTokenFromHash('')).toBeNull()
    expect(extractTokenFromHash('#other=value')).toBeNull()
  })

  it('handles token with other params after it', () => {
    expect(extractTokenFromHash('#token=abc&other=x')).toBe('abc')
  })
})

// ---------------------------------------------------------------------------
// Password strength logic (mirrors the function in ResetPasswordPage)

function passwordStrength(value: string): 'weak' | 'fair' | 'strong' {
  if (value.length < 12) return 'weak'
  const hasUpper = /[A-Z]/.test(value)
  const hasLower = /[a-z]/.test(value)
  const hasDigit = /[0-9]/.test(value)
  const hasSpecial = /[^A-Za-z0-9]/.test(value)
  const score = [hasUpper, hasLower, hasDigit, hasSpecial].filter(Boolean).length
  if (value.length >= 16 && score >= 3) return 'strong'
  if (score >= 2) return 'fair'
  return 'weak'
}

describe('passwordStrength', () => {
  it('returns weak for short passwords', () => {
    expect(passwordStrength('short1')).toBe('weak')
    expect(passwordStrength('eleven-cha')).toBe('weak') // 10 chars
  })

  it('returns fair for a 12+ char password with 2 character classes', () => {
    expect(passwordStrength('password1234')).toBe('fair') // lower + digit = 2
  })

  it('returns strong for a 16+ char password with 3+ character classes', () => {
    expect(passwordStrength('MyP@ssword1234567')).toBe('strong')
  })
})
