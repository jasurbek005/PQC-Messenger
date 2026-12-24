// Internal status body for authenticated V2 handlers only.
// Supply size and indexes from the same committed reservation, never from a client's claims.
const CHUNK = 131072
function ensure(ok: boolean) { if (!ok) throw new RangeError("Invalid media progress") }
function count(size: number) {
  ensure(Number.isSafeInteger(size) && size > 0 && size <= 104857600)
  return Math.ceil(size / CHUNK)
}
export function checkChunk(size: number, index: number, sealed: Uint8Array) {
  const n = count(size)
  ensure(Number.isInteger(index) && index >= 0 && index < n)
  ensure(sealed.byteLength === Math.min(CHUNK, size - index * CHUNK) + 16)
}
export function progress(id: Uint8Array, size: number, stored: readonly number[]): Uint8Array {
  const n = count(size)
  ensure(id.byteLength === 32 && id.some(v => v !== 0) && stored.length <= n)
  const body = new Uint8Array(42 + Math.ceil(n / 8))
  const view = new DataView(body.buffer)
  view.setUint32(0, 0x504d5302)
  body.set(id, 4)
  view.setUint32(36, size)
  view.setUint16(40, n)
  for (const i of stored) {
    ensure(Number.isInteger(i) && i >= 0 && i < n)
    const pos = 42 + (i >> 3), mask = 1 << (i & 7)
    ensure((body[pos] & mask) === 0)
    body[pos] |= mask
  }
  return body
}
