// Which sidebar/home category sections are open.
//
// Shared between the sidebar and the home grid on purpose: "分類" is one idea
// to the user, so collapsing JAV in one place collapses it in the other.
//
// Sections start closed. What gets stored is therefore the set of *open* ones
// — the deviation from the default — so a category added later inherits the
// default instead of behaving unpredictably because it is missing from an old
// saved list. (Same reasoning as ScopePicker's `flipped`.)
//
// Why closed by default matters here: the library is 619 characters and 465
// of them are 未分類, so the home grid was rendering ~620 avatar cards, three
// quarters of which nobody had asked to see.
import { reactive } from 'vue'
// Explicit extension, like videosearch.js: tests/groups.test.mjs loads this
// module straight from node, where Vite's extensionless resolution does not
// apply. Vite is happy with the full name either way.
import { api } from './api.js'

const LS_KEY = 'vam.groups.open'

function load() {
  try {
    const v = JSON.parse(localStorage.getItem(LS_KEY) || '[]')
    return Array.isArray(v) ? v : []
  } catch { return [] }
}

export const groupState = reactive({ open: new Set(load()) })

function persist() {
  localStorage.setItem(LS_KEY, JSON.stringify([...groupState.open]))
}

export function isOpen(name) {
  return groupState.open.has(name)
}

export function toggleGroup(name) {
  const s = new Set(groupState.open)
  s.has(name) ? s.delete(name) : s.add(name)
  groupState.open = s
  persist()
}

/** Force a section open — used to reveal a search hit or the current character. */
export function openGroup(name) {
  if (!name || groupState.open.has(name)) return
  const s = new Set(groupState.open)
  s.add(name)
  groupState.open = s
  persist()
}

export function setAllGroups(names, open) {
  groupState.open = open ? new Set(names) : new Set()
  persist()
}

// ── membership and per-group display settings ────────────────────────────────
//
// The sidebar and the home grid each used to fetch /api/groups into their own
// refs, which was fine while the answer only drove their own rendering. It no
// longer is: App.vue has to know which group the open character belongs to
// before it can decide which tabs to draw, and three components holding three
// copies of that would drift the moment one of them saved.
//
// `groups` is what every page draws: the manual membership plus each archive
// root's default category (backend core/rootgroups.py). Anything that *saves*
// membership must start from `manual` instead — posting `groups` back would
// turn every default into a manual choice that no longer follows its root.
export const groupData = reactive({
  groups: {},     // { group: [charName, ...] } — effective, for drawing
  manual: {},     // { group: [charName, ...] } — what is stored, for saving
  unsorted: [],   // put in 未分類 by hand: a root's default leaves them there
  defaults: {},   // { charName: group } — the root's default, where one agrees
  conflicts: {},  // { charName: [{root, group}] } — roots that disagree
  auto: [],       // characters placed by a default rather than by hand
  order: [],
  view: {},       // { group: {videos, profile, ratio, poster} } — deviations only
  ready: false,
})

export function applyGroups(d) {
  groupData.groups = d.groups || {}
  // an older server answers without `manual`: then everything is manual
  groupData.manual = d.manual || d.groups || {}
  groupData.unsorted = d.unsorted || []
  groupData.defaults = d.defaults || {}
  groupData.conflicts = d.conflicts || {}
  groupData.auto = d.auto || []
  groupData.order = d.order || []
  groupData.view = d.view || {}
  groupData.ready = true
}

/**
 * The body that moves one character, built from the stored lists.
 * `target`: a group name, '' for 未分類 (a choice that is remembered), or
 * null for "back to the root's default" (no manual entry at all).
 */
export function moveBody(name, target, data = groupData) {
  const groups = {}
  for (const g of data.order)
    groups[g] = (data.manual[g] || []).filter(n => n !== name)
  if (target) (groups[target] = groups[target] || []).push(name)
  const unsorted = (data.unsorted || []).filter(n => n !== name)
  if (target === '') unsorted.push(name)
  return { groups, order: data.order, unsorted }
}

/** Unresolved conflicts: roots disagree and the user has not chosen yet. */
export function openConflicts(data = groupData) {
  const placed = new Set(Object.values(data.manual).flat())
  const chose = new Set(data.unsorted || [])
  return Object.keys(data.conflicts || {}).filter(n => !placed.has(n) && !chose.has(n))
}

export async function loadGroups() {
  try {
    applyGroups(await api('/api/groups'))
  } catch { /* the sidebar still renders; everything falls back to defaults */ }
}
