// Waiting for the server to come back after it restarted itself (設定 → AI 功能
// after installing, 設定 → 更新 after swapping the files).
//
// "Answers again" is not enough: the old process answers for a moment after
// the request, and an update that rolled back starts the old version again.
// So the wait is over when /api/auth/me reports a different start time than
// before — a new process — and the caller reads the version from it.
//
// The pure loop is exported for tests/restartwait.test.mjs, which is why the
// imports spell out their extensions.
import { api } from './api.js'
import { t } from './i18n.js'

/** How an update went, from data/update/result.json. `stuck`: files another
 *  program held open, so the old version could not be put back completely. */
export function updateOutcome(r) {
  if (r.ok) return t('已更新到 v{v}', { v: r.to })
  if (r.stuck) return t('更新到 v{to} 沒有成功，而且有 {n} 個檔案沒有換回舊版。請看 data 資料夾裡 logs 的 UPDATE 記錄檔', { to: r.to, n: r.stuck })
  return t('更新到 v{to} 沒有成功，已換回 v{from}', { to: r.to, from: r.from })
}

// An update measured here: about 10 s to download nothing (cached), stop,
// swap 3,000 files and start; a slow disk or a rollback (90 s of waiting for
// the new version, then the old one starting) takes longer. Three minutes
// covers the rollback with room to spare.
export const RESTART_TIMEOUT_MS = 180000
const POLL_MS = 2000

/** Resolves to the new /api/auth/me answer, or null after `timeoutMs`. */
export async function waitForRestart(startedBefore, {
  timeoutMs = RESTART_TIMEOUT_MS, pollMs = POLL_MS,
  ask = () => api('/api/auth/me'),
  sleep = ms => new Promise(r => setTimeout(r, ms)),
  now = () => Date.now() } = {}) {
  const t0 = now()
  while (now() - t0 < timeoutMs) {
    await sleep(pollMs)
    try {
      const me = await ask()
      const started = me?.server?.started
      if (started && started !== startedBefore) return me
    } catch { /* down, or the proxy with nothing behind it: keep waiting */ }
  }
  return null
}
