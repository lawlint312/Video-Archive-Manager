<script setup>
import { ref, onMounted } from 'vue'
import { api, errText } from '../api'
import { store } from '../store'
import Icon from './Icon.vue'
import { t, N_ } from '../i18n'
import { POLICY, passwordProblem } from '../password'

// Empty, not 'admin'. The prefill dated from the first commit, when this only
// ever ran on localhost. Once the login page was reachable from the internet
// (2026-09-15) it handed every visitor the administrator's username for free,
// leaving only the password to guess. The browser's own autofill still
// works for the real user through the autocomplete attributes below.
const username = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)
// Second step. The ticket is all the server gives back for an account with
// two-factor on — no cookie, so nothing is signed in until the code is right.
const ticket = ref('')
const code = ref('')
const recoveryLeft = ref(null)

async function submit() {
  error.value = ''
  busy.value = true
  try {
    const r = await api('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username: username.value, password: password.value }),
    })
    if (r.need_2fa) {
      ticket.value = r.ticket
      code.value = ''
      return
    }
    store.user = r
    store.loginNotice = ''
  } catch (e) {
    error.value = e.status === 401 ? t('帳號或密碼錯誤') : (t('登入失敗：') + errText(e))
  } finally {
    busy.value = false
  }
}

async function submitCode() {
  error.value = ''
  busy.value = true
  try {
    const r = await api('/api/auth/login/2fa', {
      method: 'POST',
      body: JSON.stringify({ ticket: ticket.value, code: code.value }),
    })
    // Says it out loud: a recovery code is one of ten and does not come back.
    if (r.recovery_used) recoveryLeft.value = r.recovery_left
    store.loginNotice = r.recovery_used
      ? t('已使用一組備用碼，還剩 {n} 組。建議到「兩步驟驗證」重新產生。', { n: r.recovery_left })
      : ''
    store.user = r
  } catch (e) {
    error.value = errText(e)
    // The ticket is gone after too many wrong codes — say so by going back.
    if (String(e.detail || '').includes('重新登入')) {
      ticket.value = ''
      password.value = ''
    }
  } finally {
    busy.value = false
  }
}

function backToPassword() { ticket.value = ''; code.value = ''; error.value = '' }

// ── first start: no account yet (core/firstrun.py) ──
// The server answers "needed" until the first administrator exists, and lets
// only this machine create it. Before, that meant `set VAM_ADMIN_PASSWORD` in
// a console or a random password fished out of the log file.
const setup = ref(null)          // null: a normal sign-in page
const newPw = ref('')
const newPw2 = ref('')
// a template cannot reach `location`; the port is whatever this page came from
const localUrl = `http://localhost:${globalThis.location?.port || '8301'}/`
const CHECKS = {
  ffmpeg: { name: 'FFmpeg', what: N_('轉檔、剪輯、縮圖表、讀取影片時長') },
  pillow: { name: 'Pillow', what: N_('縮圖表拼貼、照片縮圖、圖片去重') },
  mp4box: { name: 'MP4Box', what: N_('影格時序修復（選用）') },
}
function checkState(c) {
  if (c.ok) return t('已安裝')
  return c.too_old ? t('版本太舊（需要 8 以上）') : t('沒有安裝')
}

onMounted(async () => {
  try {
    const r = await api('/api/setup')
    if (r.needed) {
      setup.value = r
      username.value = r.username || 'admin'
    }
  } catch { /* an older server: the normal sign-in page */ }
})

async function submitSetup() {
  error.value = passwordProblem(newPw.value)
    || (newPw.value !== newPw2.value ? t('兩次輸入的密碼不一樣') : '')
  if (error.value) return
  busy.value = true
  try {
    store.user = await api('/api/setup', {
      method: 'POST',
      body: JSON.stringify({ username: username.value, password: newPw.value }),
    })
    store.loginNotice = ''
  } catch (e) {
    error.value = errText(e)
    // someone else finished it a moment ago: back to signing in
    if (e.status === 409) { setup.value = null; username.value = '' }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="login-wrap">
    <div class="login-card">
      <h1><img class="logo" src="/brand-lockup.png"
               alt="Video Archive Manager" /></h1>
      <!-- first start: create the administrator -->
      <template v-if="setup">
        <p class="sub">{{ t('第一次啟動：建立管理員帳號') }}</p>
        <form v-if="setup.local" class="login-form" @submit.prevent="submitSetup">
          <div class="step2">{{ t('之後就用這組帳號密碼登入，請記好。') }}</div>
          <input v-model="username" name="username" autocomplete="username"
                 :placeholder="t('帳號')" autocapitalize="off" spellcheck="false" />
          <input v-model="newPw" name="new-password" type="password"
                 autocomplete="new-password" :placeholder="t('密碼')" />
          <input v-model="newPw2" type="password" autocomplete="new-password"
                 :placeholder="t('再輸入一次密碼')" />
          <div class="step2">{{ t(POLICY) }}</div>
          <button class="btn" type="submit" :disabled="busy || !username || !newPw">
            {{ busy ? t('建立中…') : t('建立並登入') }}
          </button>
        </form>
        <div v-else class="step2">
          {{ t('請在執行 VAM 的那台電腦上打開 {url}，完成第一次設定。',
               { url: localUrl }) }}
        </div>
        <div v-if="setup.checks" class="checks">
          <div class="chead">{{ t('這台電腦的元件') }}</div>
          <div v-for="c in setup.checks" :key="c.key" class="crow" :class="{ bad: !c.ok }"
               :title="c.version || c.path || ''">
            <Icon :name="c.ok ? 'check' : 'warn'" :size="13" />
            <span class="cname">{{ CHECKS[c.key]?.name || c.key }}</span>
            <span class="cstate">{{ checkState(c) }}</span>
            <div class="cwhat">{{ t(CHECKS[c.key]?.what || '') }}</div>
          </div>
          <div v-if="setup.checks.some(c => !c.ok)" class="step2">
            {{ t('缺少的元件不影響登入，只是對應的功能不能用；裝好後重新啟動 VAM 即可。') }}
          </div>
        </div>
      </template>

      <p v-else class="sub">{{ t('請登入') }}</p>
      <!-- A real <form> with name/autocomplete so password managers recognise
           the pair and offer to save and fill it. -->
      <form v-if="!setup && !ticket" class="login-form" @submit.prevent="submit">
        <input v-model="username" name="username" autocomplete="username"
               :placeholder="t('帳號')" autocapitalize="off" spellcheck="false" />
        <input v-model="password" name="password" type="password"
               autocomplete="current-password" :placeholder="t('密碼')" />
        <button class="btn" type="submit" :disabled="busy">
          {{ busy ? t('登入中…') : t('登入') }}
        </button>
      </form>

      <!-- second step -->
      <form v-else-if="!setup" class="login-form" @submit.prevent="submitCode">
        <div class="step2">
          {{ t('輸入驗證 App 上的 6 位數字。手機不在身邊時，也可以輸入一組備用碼。') }}
        </div>
        <input v-model="code" name="one-time-code" autocomplete="one-time-code"
               inputmode="text" :placeholder="t('000000 或備用碼')"
               autocapitalize="characters" spellcheck="false" autofocus />
        <button class="btn" type="submit" :disabled="busy || !code">
          {{ busy ? t('驗證中…') : t('驗證') }}
        </button>
        <button type="button" class="linkbtn" @click="backToPassword">{{ t('重新輸入密碼') }}</button>
      </form>
      <div v-if="error" class="err">{{ error }}</div>
      <div v-else-if="store.loginNotice" class="notice">{{ store.loginNotice }}</div>
    </div>
  </div>
</template>

<style scoped>
.login-wrap {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
}
.login-card {
  background: var(--panel);
  border: 1px solid #313148;
  border-radius: 12px;
  padding: 32px;
  width: 320px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}
/* the artwork carries the wordmark, so there is no text to size —
   width is capped rather than fixed so a narrow window still fits it */
h1 { margin: 0 0 2px; }
.logo { display: block; width: min(260px, 70vw); height: auto; }
.sub { color: var(--dim); margin: 0 0 8px; font-size: 13px; }
.err { color: var(--danger); font-size: 13px; }
.notice { color: #6cc28a; font-size: 13px; }
.step2 { color: var(--dim); font-size: 12px; line-height: 1.6; text-align: left; }
.linkbtn { background: none; border: none; color: var(--dim); font-size: 12px;
  cursor: pointer; }
.linkbtn:hover { color: var(--accent); }
/* same column and spacing the inputs had as direct children of the card */
.login-form { display: flex; flex-direction: column; gap: 12px; margin: 0; }
.checks { display: flex; flex-direction: column; gap: 6px; margin-top: 4px;
  border-top: 1px solid #313148; padding-top: 12px; }
.chead { color: var(--dim); font-size: 12px; }
.crow { font-size: 13px; display: grid; grid-template-columns: 16px auto 1fr;
  column-gap: 6px; align-items: center; color: #6cc28a; }
.crow.bad { color: var(--warn, #e0b050); }
.cname { color: var(--text, #ddd); }
.cstate { justify-self: end; font-size: 12px; }
.cwhat { grid-column: 2 / 4; color: var(--dim); font-size: 11px; }
</style>
