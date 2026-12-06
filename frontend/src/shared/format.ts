import type { Scalar } from './types'

export const titleCase = (text: string) => text.replace(/_/g, ' ').replace(/^./, (letter) => letter.toUpperCase())
export const currency = (n: Scalar, cents = false) => new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', maximumFractionDigits: cents ? 2 : 0, minimumFractionDigits: cents ? 2 : 0,
}).format(Number(n))
export const number = (n: Scalar) => new Intl.NumberFormat('en-US', { maximumFractionDigits: 1 }).format(Number(n))
export const usdCost = (n: Scalar) => {
  const value = Number(n)
  return `$${value.toFixed(value === 0 || value >= 1 ? 2 : 8)}`
}
export const duration = (n: Scalar) => Number(n) >= 1000 ? `${(Number(n) / 1000).toFixed(1)} s` : `${number(n)} ms`
export const dateLabel = (date: string, year = false) => new Date(date.length === 10 ? `${date}T00:00:00` : date)
  .toLocaleDateString('en-US', { month: 'short', day: 'numeric', ...(year ? { year: 'numeric' } : {}) })
export const code = (prefix: string, value: number) => `${prefix}-${String(value).padStart(4, '0')}`
export const initials = (name: string) => name.split(/\s+/).slice(0, 2).map((word) => word[0]?.toUpperCase()).join('')
export const todayISO = () => {
  const date = new Date()
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}
