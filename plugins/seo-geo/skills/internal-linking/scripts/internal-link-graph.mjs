#!/usr/bin/env node
// Adapted from Illyism/seo-skills (`seo/internal-linking/scripts/internal-link-graph.mjs`), MIT License.
// Modified 2026 by Common Stewards: full Astro/Markdown/JSX route detection, cross-platform Astro
// chrome detection, symlink-safe traversal, and configurable PRIORITY_ROUTES pattern.
//
// Usage:
//   SITE="https://example.com" node internal-link-graph.mjs > seo/internal-link-graph.before.json
//   PRIORITY_ROUTES="^/(donate|calendar|tools)(/|$)" node internal-link-graph.mjs > seo/internal-link-graph.json
import { lstatSync, readFileSync, readdirSync } from 'node:fs'
import { join, sep } from 'node:path'

const ROOTS = ['app', 'pages', 'content', 'src', 'components']
const EXT = /\.(mdx?|[jt]sx?|astro)$/
// Files whose links appear sitewide (layouts, nav, header, footer, sidebar): counted as sitewide chrome, not contextual.
const CHROME = /((?:layout|base-?layout)\.(?:[jt]sx?|astro)$|(?:nav|header|footer|sidebar)[^/]*\.(?:[jt]sx?|astro)$)/i
const DEFAULT_PRIORITY =
  '^/(pricing|use-cases|vs|alternatives|tools|features|integrations|compare|learn-with-us|calendar|donate|get-involved|water|services|contact)(/|$)|-alternative$'
const PRIORITY_RE = new RegExp(process.env.PRIORITY_ROUTES || DEFAULT_PRIORITY)
const SITE = (process.env.SITE ?? '').replace(/\/+$/, '')

const walk = (dir, out = []) => {
  let names
  try { names = readdirSync(dir) } catch { return out }
  for (const n of names) {
    if (n === 'node_modules' || n.startsWith('.')) continue
    const p = join(dir, n)
    let st
    try { st = lstatSync(p) } catch { continue }
    if (st.isSymbolicLink()) continue
    if (st.isDirectory()) walk(p, out)
    else if (st.isFile() && EXT.test(n)) out.push(p)
  }
  return out
}

const norm = (p) => (p.length > 1 ? p.replace(/\/+$/, '') : p)

function routeOf(file) {
  const f = file.split(sep).join('/')
  let m
  if ((m = f.match(/^(?:src\/)?content\/(.+)\.mdx?$/))) {
    return norm('/' + m[1].replace(/(^|\/)index$/, ''))
  }
  if ((m = f.match(/^(?:src\/)?app\/(?:(.*)\/)?page\.[jt]sx?$/))) {
    const r = (m[1] ?? '').replace(/\([^)]*\)\/?/g, '')
    return r.includes('[') ? null : norm('/' + r)
  }
  if ((m = f.match(/^(?:src\/)?pages\/(.+)\.(?:[jt]sx?|astro|mdx?)$/))) {
    if (/^(_|api\/)/.test(m[1]) || m[1].includes('[')) return null
    return norm('/' + m[1].replace(/(^|\/)index$/, ''))
  }
  return null
}

const pages = new Map()
const inbound = new Map()
const sitewide = new Set()

for (const file of [...new Set(ROOTS.flatMap((r) => walk(r)))]) {
  const normFile = file.split(sep).join('/')
  let text = readFileSync(file, 'utf8')
  if (SITE) text = text.split(SITE).join('')
  const links = new Set()
  for (const re of [/\]\((\/[^)\s"'#?]*)/g, /href=\{?\s*["'`](\/[^"'`#?\s]*)/g]) {
    for (const m of text.matchAll(re)) {
      if (!m[1].includes('${')) links.add(norm(m[1]))
    }
  }
  if (CHROME.test(normFile)) {
    links.forEach((l) => sitewide.add(l))
    continue
  }
  const route = routeOf(file)
  if (!route) continue
  pages.set(route, normFile)
  for (const l of links) {
    if (l !== route) {
      if (!inbound.has(l)) inbound.set(l, new Set())
      inbound.get(l).add(route)
    }
  }
}

const rows = [...pages]
  .map(([route, file]) => ({
    route,
    file,
    contextualInbound: inbound.get(route)?.size ?? 0,
    linkedFrom: [...(inbound.get(route) ?? [])],
    inNavOrFooter: sitewide.has(route),
    priority: PRIORITY_RE.test(route),
  }))
  .sort((a, b) => a.contextualInbound - b.contextualInbound)

console.log(
  JSON.stringify(
    {
      generatedAt: new Date().toISOString(),
      orphanPriorityPages: rows.filter((r) => r.priority && r.contextualInbound < 3).map((r) => r.route),
      pages: rows,
    },
    null,
    2,
  ),
)
