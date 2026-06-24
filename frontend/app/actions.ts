export const runtime = 'nodejs'
export const preferredRegion = ['iad1','sfo1']
export const dynamic = 'force-dynamic'

const base = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://127.0.0.1:8000'
const fullUrl = `${base}/api/models/build`

export async function buildModel(formData: FormData) {
  const res = await fetch(fullUrl, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify({
      ticker: String(formData.get('ticker') || '').toUpperCase(),
      years: Number(formData.get('years') || 5),
    }),
    next: { revalidate: 0 },
  })

  const text = await res.text()
  const data = text ? (() => { try { return JSON.parse(text) } catch { return text } })() : null

  if (!res.ok) {
    return { ok: false as const, status: res.status, body: data }
  }
  return { ok: true as const, status: res.status, body: data }
}
