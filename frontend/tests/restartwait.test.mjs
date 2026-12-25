// Waiting for the server to come back after it restarted itself.
//
//     node tests/restartwait.test.mjs        (from frontend/)
//
// "It answers" is not the signal: the old process answers for a moment after
// the restart was asked for. A different start time is.

import { register } from 'node:module'
register('./extloader.mjs', import.meta.url)

globalThis.localStorage = {
  getItem: () => null, setItem: () => {}, removeItem: () => {}, clear: () => {},
}

const { waitForRestart } = await import('../src/restartwait.js')

let failed = 0
function check(name, got, want) {
  const g = JSON.stringify(got), w = JSON.stringify(want)
  if (g === w) console.log(`  OK   ${name}`)
  else { console.log(`  FAIL ${name}\n         got ${g}\n    expected ${w}`); failed++ }
}

function clock() {
  let t = 0
  return { now: () => t, sleep: async ms => { t += ms } }
}

// answers in turn: the old process, then nothing, then the new one
function server(seq) {
  let i = 0
  return async () => {
    const s = seq[Math.min(i++, seq.length - 1)]
    if (s === 'down') throw { status: 0 }
    if (s === 502) throw { status: 502 }
    return { server: { started: s, version: s === 200 ? '1.5.1' : '1.5.0' } }
  }
}

{
  const c = clock()
  const me = await waitForRestart(100, { ...c, ask: server([100, 100, 'down', 502, 200]) })
  check('the old process answering is not the end of the wait', me?.server?.started, 200)
  check('the new version is read from the new answer', me?.server?.version, '1.5.1')
  check('five polls, two seconds apart', c.now(), 10000)
}
{
  const c = clock()
  const me = await waitForRestart(100, { ...c, timeoutMs: 20000, ask: server(['down']) })
  check('never back: null after the timeout', me, null)
  check('…and not long after it', c.now(), 20000)
}
{
  const c = clock()
  const me = await waitForRestart(100, { ...c, timeoutMs: 20000, ask: server([100]) })
  check('the old process that never stopped is not a restart', me, null)
}
{
  const c = clock()
  const me = await waitForRestart(undefined, { ...c, ask: server(['down', 300]) })
  check('no start time known before: any answer with one will do', me?.server?.started, 300)
}

console.log(failed ? `\n${failed} failed` : '\nall passed')
process.exit(failed ? 1 : 0)
