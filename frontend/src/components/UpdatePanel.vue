<script setup>
// 設定 → 更新: is there a newer release on GitHub, and — for the Windows
// package and the installer, which are the same folder — download, check and
// swap it in from here (backend core/updater.py). The swap is done by a
// script outside the server, which stops it, moves the old files aside,
// starts the new version and puts the old files back if that does not
// answer within 90 s. Other install methods get the steps for theirs.
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { api, errText } from '../api.js'
import { store } from '../store.js'
import { t } from '../i18n.js'
import { ts } from '../serverstrings.js'
import { waitForRestart, updateOutcome } from '../restartwait.js'

const st = ref(null)
const err = ref('')
const checking = ref(false)
const job = ref(null)
const restarting = ref(false)
let timer = null

function keep(v) {
  st.value = v
  store.update = v
}

async function load() {
  try {
    keep(await api('/api/update'))
    err.value = ''
    if (st.value.job_id && job.value?.id !== st.value.job_id) follow(st.value.job_id)
  } catch (e) { err.value = errText(e) }
}

async function checkNow() {
  checking.value = true
  err.value = ''
  try { keep({ ...st.value, ...(await api('/api/update/check', { method: 'POST' })) }) }
  catch (e) { err.value = errText(e) }
  finally { checking.value = false }
}

async function setAuto(on) {
  try {
    await api('/api/settings', { method: 'POST', body: JSON.stringify({ update_auto_check: on }) })
    st.value = { ...st.value, auto: on }
  } catch (e) { err.value = errText(e) }
}

// The server goes away at the end of the job; a failed poll after the
// download is the swap starting, not an error.
async function follow(id) {
  clearTimeout(timer)
  try { job.value = await api(`/api/jobs/${id}`) }
  catch (e) {
    if (job.value?.progress?.step === 'unpack' || e?.status === 0) return afterSwap()
    err.value = errText(e)
    return
  }
  if (job.value.status === 'running') timer = setTimeout(() => follow(id), 1000)
  else if (job.value.status === 'done') afterSwap()
}

let before = null
async function apply() {
  if (!confirm(t('更新到 v{v}：VAM 會停止約半分鐘，正在看的影片與執行中的工作都會中斷。資料不會被動到。開始更新？',
                 { v: st.value.latest }))) return
  before = store.user?.server?.started
  err.value = ''
  try { follow((await api('/api/update/apply', { method: 'POST' })).job_id) }
  catch (e) { err.value = errText(e) }
}

async function afterSwap() {
  if (restarting.value) return
  restarting.value = true
  const me = await waitForRestart(before ?? store.user?.server?.started)
  if (me) {
    // the swap script writes how it went a few seconds after the new version
    // first answers (its next /api/health poll); the reloaded page tells it
    for (let i = 0; i < 10; i++) {
      try { if ((await api('/api/update')).result) break } catch { /* still starting */ }
      await new Promise(r => setTimeout(r, 1500))
    }
    location.reload()
    return
  }
  restarting.value = false
  err.value = t('VAM 沒有在 3 分鐘內重新啟動。請執行 status.bat 查看，或手動 start.bat')
}

async function cancel() {
  try { await api('/api/update/cancel', { method: 'POST' }) } catch (e) { err.value = errText(e) }
}

async function dismiss() {
  try { await api('/api/update/result/dismiss', { method: 'POST' }) } catch { /* shown again next time */ }
  st.value = { ...st.value, result: null }
}

onMounted(load)
onUnmounted(() => clearTimeout(timer))

const running = computed(() => job.value?.status === 'running')
const failed = computed(() => job.value?.status === 'error' ? ts(job.value.error) : '')
const progressText = computed(() => {
  const p = job.value?.progress
  if (restarting.value) return t('正在換上新版並重新啟動…')
  if (!p || typeof p !== 'object') return t('準備中…')
  if (p.step === 'download') {
    const mb = n => (n / 2 ** 20).toFixed(0)
    return p.total ? t('下載中 {done} / {total} MB', { done: mb(p.done), total: mb(p.total) })
                   : t('下載中 {done} MB', { done: mb(p.done) })
  }
  if (p.step === 'verify') return t('檢查檔案（SHA-256）…')
  if (p.step === 'unpack') return t('解壓縮…')
  return ''
})
const checkedText = computed(() => {
  const s = st.value?.checked_at
  if (!s) return t('還沒有檢查過')
  const d = new Date(s * 1000)
  const p = n => String(n).padStart(2, '0')
  return t('上次檢查：{time}', { time: `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}` })
})
const published = computed(() => (st.value?.published || '').slice(0, 10))
const sizeMb = computed(() => st.value?.asset?.size ? Math.round(st.value.asset.size / 2 ** 20) : 0)
</script>

<template>
  <div v-if="!st && !err" class="fhint">{{ t('讀取中…') }}</div>
  <template v-if="st">
    <div v-if="st.result" class="card note" :class="st.result.ok ? 'okcard' : 'badcard'">
      <div class="lab">{{ updateOutcome(st.result) }}</div>
      <div v-if="!st.result.ok" class="fhint mono">{{ st.result.message }}</div>
      <div class="frow"><button class="btn ghost" @click="dismiss">{{ t('知道了') }}</button></div>
    </div>

    <div class="sec">{{ t('版本') }}</div>
    <div class="card">
      <div class="item line"><span class="lab">{{ t('目前') }}</span><span class="dim">v{{ st.current }}</span></div>
      <div class="item line"><span class="lab">{{ t('最新') }}</span>
        <span class="dim">
          <template v-if="st.latest">v{{ st.latest }}<span v-if="published">（{{ published }}）</span></template>
          <template v-else>—</template>
          <span v-if="st.newer" class="newtag">{{ t('有新版本') }}</span>
        </span></div>
      <div class="item">
        <div class="line">
          <span class="fhint">{{ checkedText }}</span>
          <button class="btn ghost" :disabled="checking || running" @click="checkNow">
            {{ checking ? t('檢查中…') : t('檢查更新') }}</button>
        </div>
        <div v-if="st.error" class="fhint bad">{{ t('無法連線到 GitHub：{error}', { error: st.error }) }}</div>
      </div>
      <label class="item line">
        <span class="lab">{{ t('自動檢查') }}
          <span class="fhint">{{ t('管理員登入時，每 12 小時最多問 GitHub 一次；只讀版本資訊，不會自己下載。') }}</span></span>
        <input type="checkbox" class="cb" :checked="st.auto" @change="setAuto($event.target.checked)" />
      </label>
    </div>

    <template v-if="st.newer">
      <div class="sec">{{ t('v{v} 的更新內容', { v: st.latest }) }}</div>
      <div class="card note">
        <div v-if="st.notes" class="notes">{{ st.notes }}</div>
        <a v-if="st.url" class="lnk" :href="st.url" target="_blank" rel="noopener noreferrer">{{ t('在 GitHub 上看') }}</a>
      </div>

      <div class="sec">{{ t('安裝') }}</div>
      <div class="card note">
        <template v-if="st.kind === 'portable'">
          <template v-if="running || restarting">
            <div class="lab">{{ progressText }}</div>
            <div v-if="!restarting && job?.progress?.step === 'download'" class="frow">
              <button class="btn ghost" @click="cancel">{{ t('取消') }}</button></div>
          </template>
          <template v-else>
            <div v-if="failed" class="fhint bad">{{ t('更新失敗：{error}', { error: failed }) }}</div>
            <div class="frow">
              <button class="btn" :disabled="!st.can_apply" @click="apply">
                {{ t('下載並更新到 v{v}', { v: st.latest }) }}<span v-if="sizeMb">（{{ sizeMb }} MB）</span></button>
            </div>
            <div v-if="!st.can_apply" class="fhint bad">{{ t('這個版本沒有附上 Windows 免安裝版，請到 GitHub 下載。') }}</div>
            <div class="fhint">{{ t('下載的檔案會比對 GitHub 公布的 SHA-256。data、cache 與已安裝的 AI 套件不會被動到；新版沒有在 90 秒內正常啟動，就自動換回目前的版本。') }}</div>
          </template>
        </template>
        <div v-else-if="st.kind === 'git'" class="fhint">
          {{ t('這份 VAM 是用 git 取得的：在專案資料夾執行 git pull，再重新啟動（run-server.bat 會自己重建介面）。') }}</div>
        <div v-else-if="st.kind === 'docker'" class="fhint">
          {{ t('Docker 版：在專案資料夾執行 git pull，再 docker compose up -d --build。') }}</div>
        <div v-else class="fhint">
          {{ t('這種安裝方式不能自動更新：到 GitHub 下載新版，把程式檔案換掉（data 資料夾保留），再重新啟動。') }}</div>
      </div>
    </template>
  </template>
  <div v-if="err" class="err">{{ err }}</div>
</template>

<style scoped>
.fhint { color: var(--dim); font-size: 11px; margin-top: 4px; line-height: 1.6; }
.fhint.bad, .bad { color: var(--danger); }
.fhint.mono { font-family: ui-monospace, Consolas, monospace; word-break: break-all; }
.sec { font-size: 12px; color: var(--dim); margin: 12px 2px 2px; }
.card { background: var(--card); border-radius: 12px; padding: 0 16px;
  border: 1px solid #ffffff0d; }
.card.note { padding: 10px 16px 12px; }
.okcard { border-color: #6cc28a66; }
.badcard { border-color: var(--danger); }
.item { display: flex; flex-direction: column; gap: 6px; padding: 12px 0;
  border-bottom: 1px solid #ffffff12; }
.item:last-child { border-bottom: none; }
.line { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.item.line { flex-direction: row; }
label.item.line { cursor: pointer; }
.lab { font-size: 13px; font-weight: 500; margin: 0; display: flex; flex-direction: column; }
.dim { color: var(--dim); font-size: 12px; text-align: right; }
.cb { width: 18px; height: 18px; margin: 0; accent-color: var(--accent); cursor: pointer; flex: 0 0 auto; }
.newtag { margin-left: 8px; background: var(--accent); color: #fff; border-radius: 9px;
  padding: 1px 8px; font-size: 11px; }
.notes { white-space: pre-wrap; font-size: 12px; line-height: 1.6; max-height: 260px;
  overflow-y: auto; margin-bottom: 6px; }
.lnk { color: var(--accent); font-size: 12px; }
.frow { display: flex; gap: 8px; align-items: center; margin-top: 10px; }
.err { color: var(--danger); font-size: 12px; margin-top: 8px; white-space: pre-line; }
</style>
