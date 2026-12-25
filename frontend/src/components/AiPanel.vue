<script setup>
// 設定 → AI 功能: what the face recognition and person detection need, and one
// button that installs it (backend core/aiinstall.py). Before this it was a
// console, `pip install -r requirements-ai.txt`, and on Windows C++ Build
// Tools first. The packages load only in a new process, so it ends with a
// restart, done from here where the install method allows it.
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { api, errText } from '../api.js'
import { store } from '../store.js'
import { t } from '../i18n.js'
import { ts } from '../serverstrings.js'
import { waitForRestart } from '../restartwait.js'

const st = ref(null)
const err = ref('')
const job = ref(null)          // /api/jobs/<id> of the install
const restarting = ref(false)
let timer = null

async function load() {
  try {
    st.value = await api('/api/ai/status')
    err.value = ''
    if (st.value.job_id && job.value?.id !== st.value.job_id) follow(st.value.job_id)
  } catch (e) { err.value = errText(e) }
}

async function follow(id) {
  clearTimeout(timer)
  try { job.value = await api(`/api/jobs/${id}`) } catch (e) { err.value = errText(e); return }
  if (job.value.status === 'running') timer = setTimeout(() => follow(id), 1500)
  else load()
}

async function install() {
  if (!confirm(t('會下載約 10 GB 的套件（PyTorch、onnxruntime 等），視網路速度需要十幾分鐘到一小時以上。開始安裝？'))) return
  err.value = ''
  try { follow((await api('/api/ai/install', { method: 'POST' })).job_id) }
  catch (e) { err.value = errText(e) }
}

async function cancel() {
  try { await api('/api/ai/install/cancel', { method: 'POST' }) } catch (e) { err.value = errText(e) }
}

async function restart() {
  const before = store.user?.server?.started
  restarting.value = true
  err.value = ''
  try { await api('/api/system/restart', { method: 'POST' }) }
  catch (e) { restarting.value = false; err.value = errText(e); return }
  if (await waitForRestart(before)) { location.reload(); return }
  restarting.value = false
  err.value = t('VAM 沒有在 3 分鐘內重新啟動。請執行 status.bat 查看，或手動 start.bat')
}

onMounted(load)
onUnmounted(() => clearTimeout(timer))

const running = computed(() => job.value?.status === 'running')
const finished = computed(() => job.value?.status === 'done')
const failed = computed(() => job.value?.status === 'error' ? ts(job.value.error) : '')

const progressText = computed(() => {
  const p = job.value?.progress
  if (!p || typeof p !== 'object') return t('準備中…')
  if (p.step === 'packages') {
    return t('安裝套件中（已 {m} 分 {s} 秒）', { m: Math.floor(p.elapsed / 60), s: p.elapsed % 60 })
  }
  if (p.step === 'model') {
    const pct = p.total ? Math.round(p.done / p.total * 100) : 0
    return t('下載人物偵測模型 {pct}%', { pct })
  }
  return ''
})
const pipLine = computed(() => job.value?.progress?.step === 'packages' ? job.value.progress.line : '')

function featureState(f, needsModel) {
  if (!f?.deps) return { text: t('未安裝'), ok: false }
  if (needsModel && !f.model) return { text: t('缺少模型檔'), ok: false }
  if (!f.gpu) return { text: t('已安裝，但沒有用到顯示卡'), ok: false }
  return { text: t('可以使用'), ok: true }
}
const faces = computed(() => featureState(st.value?.faces, false))
const person = computed(() => featureState(st.value?.person, true))
const gpuText = computed(() => {
  const g = st.value?.gpus || []
  return g.length ? g.map(x => t('{name}（驅動程式 {driver}）', x)).join(t('、')) : t('沒有找到')
})
</script>

<template>
  <div class="fhint intro">
    {{ t('人臉辨識與人物偵測需要 NVIDIA 顯示卡，以及約 10 GB 的額外套件。VAM 本身不需要它們，沒裝時其他功能照常使用。') }}
  </div>
  <div v-if="!st && !err" class="fhint">{{ t('讀取中…') }}</div>
  <template v-if="st">
    <div class="sec">{{ t('目前狀態') }}</div>
    <div class="card">
      <div class="item">
        <div class="line"><span class="lab">{{ t('人臉辨識') }}</span>
          <span class="dim" :class="{ good: faces.ok }">{{ faces.text }}</span></div>
        <div v-if="!faces.ok && st.faces?.reason" class="fhint">{{ ts(st.faces.reason) }}</div>
      </div>
      <div class="item">
        <div class="line"><span class="lab">{{ t('人物偵測') }}</span>
          <span class="dim" :class="{ good: person.ok }">{{ person.text }}</span></div>
        <div v-if="!person.ok && st.person?.reason" class="fhint">{{ ts(st.person.reason) }}</div>
      </div>
      <div class="item line"><span class="lab">{{ t('顯示卡') }}</span>
        <span class="dim">{{ gpuText }}</span></div>
      <div class="item line"><span class="lab">{{ t('可用空間') }}</span>
        <span class="dim">{{ t('{free} GB（需要 {need} GB）', { free: st.free_gb, need: st.need_gb }) }}</span></div>
    </div>

    <div class="sec">{{ t('安裝') }}</div>
    <div class="card note">
      <template v-if="running">
        <div class="lab">{{ progressText }}</div>
        <div v-if="pipLine" class="fhint mono">{{ pipLine }}</div>
        <div class="frow"><button class="btn ghost" @click="cancel">{{ t('取消') }}</button></div>
      </template>
      <template v-else-if="finished">
        <div class="lab good">{{ t('安裝完成。重新啟動 VAM 之後才會生效。') }}</div>
        <div class="frow">
          <button v-if="st.restart" class="btn" :disabled="restarting" @click="restart">
            {{ restarting ? t('重新啟動中…') : t('重新啟動 VAM') }}</button>
          <span v-else class="fhint">{{ t('請手動重新啟動 VAM（stop.bat，再 start.bat）') }}</span>
        </div>
      </template>
      <template v-else-if="st.installed && st.model">
        <div class="fhint">{{ t('已經裝好了。') }}</div>
      </template>
      <template v-else>
        <div v-for="p in st.problems" :key="p" class="fhint bad">{{ ts(p) }}</div>
        <div v-if="failed" class="fhint bad">{{ t('上次安裝失敗：{error}', { error: failed }) }}</div>
        <div class="frow">
          <button class="btn" :disabled="!st.can_install" @click="install">
            {{ st.installed ? t('下載人物偵測模型') : t('安裝 AI 功能（約 10 GB）') }}</button>
        </div>
        <div class="fhint">
          {{ t('需要 NVIDIA 顯示卡（GTX 16／RTX 20 系列以後）與 580 版以上的驅動程式。安裝過程的完整紀錄在 data 資料夾的 logs 裡。') }}
        </div>
      </template>
    </div>
    <div class="fhint">
      {{ t('人臉辨識使用的 buffalo_l 模型（約 300 MB，第一次使用時自動下載）只限非商業研究使用。') }}
    </div>
  </template>
  <div v-if="err" class="err">{{ err }}</div>
</template>

<style scoped>
.fhint { color: var(--dim); font-size: 11px; margin-top: 4px; line-height: 1.6; }
.fhint.intro { margin: 0 2px 6px; }
.fhint.bad, .bad { color: var(--danger); }
.fhint.mono { font-family: ui-monospace, Consolas, monospace; word-break: break-all; }
.sec { font-size: 12px; color: var(--dim); margin: 12px 2px 2px; }
.card { background: var(--card); border-radius: 12px; padding: 0 16px;
  border: 1px solid #ffffff0d; }
.card.note { padding: 10px 16px 12px; }
.item { display: flex; flex-direction: column; gap: 6px; padding: 12px 0;
  border-bottom: 1px solid #ffffff12; }
.item:last-child { border-bottom: none; }
.line { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.item.line { flex-direction: row; }
.lab { font-size: 13px; font-weight: 500; margin: 0; }
.dim { color: var(--dim); font-size: 12px; text-align: right; }
.good, .dim.good { color: #6cc28a; }
.fhint { word-break: break-all; }
.frow { display: flex; gap: 8px; align-items: center; margin-top: 10px; }
.err { color: var(--danger); font-size: 12px; margin-top: 8px; white-space: pre-line; }
</style>
