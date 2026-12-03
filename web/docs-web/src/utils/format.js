// 把后端 string_agg 出来的 "待实测, 待实测, 待实测" 聚合为 [{label, count}]
export function reasonList(text) {
  if (!text) return []
  const seen = new Map()
  for (const raw of String(text).split(',')) {
    const label = raw.trim()
    if (!label) continue
    seen.set(label, (seen.get(label) || 0) + 1)
  }
  return [...seen.entries()].map(([label, count]) => ({ label, count }))
}

// 一句话摘要：待实测 ×7 · 未提供 ×2
export function reasonText(text) {
  const list = reasonList(text)
  if (!list.length) return ''
  return list.map((r) => (r.count > 1 ? r.label + ' ×' + r.count : r.label)).join(' · ')
}
