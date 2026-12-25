// Category open/closed state, shared by the sidebar and the home grid.
//
//     node tests/groups.test.mjs        (from frontend/)
//
// Sections default to closed, so what is stored is the set of *open* ones.
// The case worth guarding is a category added later: it must inherit the
// default rather than pick up whatever an old saved list implies.

const store = new Map()
globalThis.localStorage = {
  getItem: k => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: k => store.delete(k),
  clear: () => store.clear(),
}

let failed = 0
function check(name, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want)
  if (g === w) console.log(`  OK   ${name}`)
  else { console.log(`  FAIL ${name}\n         got ${g}\n    expected ${w}`); failed++ }
}

const LS = 'vam.groups.open'
const G = await import('../src/groups.js')

console.log('everything starts closed')
check('nothing open', ['JAV', '未分類'].filter(G.isOpen), [])

console.log('\ntoggle')
G.toggleGroup('JAV')
check('opened', G.isOpen('JAV'), true)
check('others untouched', G.isOpen('未分類'), false)
check('persisted', JSON.parse(localStorage.getItem(LS)), ['JAV'])
G.toggleGroup('JAV')
check('closed again', G.isOpen('JAV'), false)
check('persisted', JSON.parse(localStorage.getItem(LS)), [])

console.log('\nopenGroup (used to reveal a search hit / the current character)')
G.openGroup('WEB CAM')
check('opened', G.isOpen('WEB CAM'), true)
G.openGroup('WEB CAM')
check('idempotent', JSON.parse(localStorage.getItem(LS)), ['WEB CAM'])
G.openGroup('')
check('ignores an empty name', JSON.parse(localStorage.getItem(LS)), ['WEB CAM'])

console.log('\nexpand all / collapse all')
const names = ['JAV', 'Social Media 歐美', 'WEB CAM', '未分類']
G.setAllGroups(names, true)
check('all open', names.every(G.isOpen), true)
G.setAllGroups(names, false)
check('all closed', names.some(G.isOpen), false)

console.log('\na category added later inherits the default')
G.setAllGroups(names, true)
check('a brand new name is closed, not open', G.isOpen('新分類'), false)

console.log('\nstate survives a reload')
{
  G.setAllGroups(['JAV'], true)
  const fresh = await import('../src/groups.js?reload=1')
  check('reads back what was stored', fresh.isOpen('JAV'), true)
  check('and only that', fresh.isOpen('未分類'), false)
}

console.log('\ncorrupt storage does not break startup')
{
  localStorage.setItem(LS, 'not json at all')
  const fresh = await import('../src/groups.js?reload=2')
  check('falls back to all closed', fresh.isOpen('JAV'), false)
  localStorage.setItem(LS, '{"not":"an array"}')
  const fresh2 = await import('../src/groups.js?reload=3')
  check('and rejects the wrong shape too', fresh2.isOpen('JAV'), false)
}

// A root's default category (backend core/rootgroups.py): the drawn
// `groups` include characters placed by a default, the stored `manual` does
// not. Moving one character must be built from `manual`, or every default
// would be frozen into a manual choice.
console.log('\nmoving a character with root defaults in play')
{
  const data = {
    order: ['JAV', '亞洲'],
    groups: { JAV: ['a1', 'auto1', 'auto2'], 亞洲: ['b1'] },   // drawn
    manual: { JAV: ['a1'], 亞洲: ['b1'] },                     // stored
    unsorted: ['kept'],
    conflicts: { both: [{ root: 'E:\\JAV', group: 'JAV' }, { root: 'F:\\SM', group: '亞洲' }],
                 settled: [{ root: 'E:\\JAV', group: 'JAV' }, { root: 'F:\\SM', group: '亞洲' }],
                 chosen: [{ root: 'E:\\JAV', group: 'JAV' }, { root: 'F:\\SM', group: '亞洲' }] },
  }
  data.manual.JAV.push('settled')
  data.unsorted.push('chosen')
  const into = G.moveBody('b1', 'JAV', data)
  check('into a category: built from the stored lists, defaults not frozen in',
        into.groups, { JAV: ['a1', 'settled', 'b1'], 亞洲: [] })
  check('…and keeps the 未分類 choices', into.unsorted, ['kept', 'chosen'])
  const out = G.moveBody('a1', '', data)
  check('to 未分類: out of every category', out.groups, { JAV: ['settled'], 亞洲: ['b1'] })
  check('…and remembered, so the root default leaves it there',
        out.unsorted, ['kept', 'chosen', 'a1'])
  const back = G.moveBody('kept', null, data)
  check('back to the default: no manual entry, no 未分類 choice', back.unsorted, ['chosen'])
  check('…and in no category', Object.values(back.groups).flat().includes('kept'), false)
  check('conflicts still open: not placed by hand, not chosen 未分類',
        G.openConflicts(data), ['both'])
}

console.log('\nan older server (no manual field)')
{
  G.applyGroups({ groups: { JAV: ['x'] }, order: ['JAV'] })
  check('everything counts as manual', G.groupData.manual, { JAV: ['x'] })
  check('no defaults, no conflicts', [G.groupData.defaults, G.groupData.conflicts, G.groupData.auto],
        [{}, {}, []])
}

console.log(failed ? `\nFAIL (${failed})` : '\nPASS')
process.exit(failed ? 1 : 0)
