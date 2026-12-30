// FastAPI validation responses can include submitted credentials in each input field.
// Convert known constraints to local copy and never render the raw validation objects.
export function authError(detail: unknown, fallback: string): string {
  if (typeof detail === 'string') return detail || fallback
  if (Array.isArray(detail)) {
    for (const error of detail) {
      if (error?.loc?.[1] === 'email') return 'Enter a valid email address.'
      if (error?.loc?.[1] !== 'password') continue
      if (error.type === 'string_too_long') return 'Use a password with at most 1,024 characters.'
      if (error.type === 'string_too_short') return 'Use a password with at least 8 characters.'
    }
  }
  return fallback
}
