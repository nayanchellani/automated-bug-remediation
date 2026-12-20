import type { ErrorPayload } from './index'

// Respect field limits and the encoded JSON limit, including escaped control characters.
export function encodePayload(input: ErrorPayload): string {
  const payload = {
    name: input.name.slice(0, 200),
    message: input.message.slice(0, 2000),
    stack: input.stack.slice(0, 16000),
    frames: input.frames.slice(0, 50).map(frame => ({
      ...frame, file: frame.file.slice(-500), function: frame.function?.slice(0, 200),
    })),
    route: input.route?.slice(0, 500),
    method: input.method?.slice(0, 10),
    environment: input.environment?.slice(0, 50),
    release: input.release?.slice(0, 100),
    count: Math.max(1, Math.min(10000, Math.floor(input.count || 1))),
  }
  const encoder = new TextEncoder()
  // Slicing UTF-16 can leave isolated surrogates that PostgreSQL cannot store.
  const serialize = () => JSON.stringify(payload, (_, value) =>
    typeof value === 'string' ? value.replace(/[\u0000\uD800-\uDFFF]/gu, '\uFFFD') : value)
  let body = serialize()
  while (encoder.encode(body).length >= 65536) {
    if (payload.stack.length > 512) payload.stack = payload.stack.slice(0, payload.stack.length / 2)
    else payload.frames.length = Math.floor(payload.frames.length / 2)
    body = serialize()
  }
  return body
}
