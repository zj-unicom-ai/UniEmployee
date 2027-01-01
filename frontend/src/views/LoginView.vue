<!-- 登录页：手机号或密码登录，成功跳转后台首页，需改密时跳改密页 -->
<template>
  <div class="login-page">
    <div class="login-card">
      <div class="brand-section">
        <div class="logo-mark" aria-hidden="true">U</div>
        <h1 class="brand">UniEmployee</h1>
        <p class="sub">企业级数字员工平台</p>
      </div>

      <div class="login-modes">
        <button v-for="mode in [true,false]" :key="String(mode)" :aria-pressed="mobile === mode"
          @click="mobile = mode; error = ''">{{ mode ? '手机号登录' : '密码登录' }}</button>
      </div>
      <form v-if="mobile" @submit.prevent="doLogin" class="mobile-form">
        <label for="login-phone">手机号</label>
        <n-input v-model:value="phone" size="large" placeholder="已登记的手机号"
          :input-props="{id:'login-phone', autocomplete:'tel', inputmode:'tel'}" :maxlength="16"/>
        <label for="login-code">短信验证码</label>
        <div class="code-row">
          <n-input v-model:value="code" size="large" placeholder="6 位验证码" :maxlength="6"
            :input-props="{id:'login-code', autocomplete:'one-time-code', inputmode:'numeric'}"/>
          <button type="button" class="send-code" :disabled="!phone.trim() || countdown > 0 || sending" @click="sendCode">
            {{ sending ? '发送中…' : countdown ? countdown + ' 秒后重发' : '获取验证码' }}
          </button>
        </div>
        <small>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
            <path d="M12 2 3 6v6q0 6 9 10 9-4 9-10V6Z"/><path d="m8 12 3 3 5-6"/>
          </svg>
          首次登录将自动验证预留手机号
        </small>
        <button hidden type="submit">登录</button>
      </form>
      <n-form v-else ref="formRef" :model="form" :rules="rules" @keyup.enter="doLogin" class="login-form">
        <n-form-item path="username" label="用户名">
          <n-input
            v-model:value="form.username"
            placeholder="用户名"
            size="large"
            :input-props="{ autocomplete: 'username' }"
            clearable
          />
        </n-form-item>
        <n-form-item path="password" label="密码">
          <n-input
            v-model:value="form.password"
            type="password"
            show-password-on="click"
            placeholder="密码"
            size="large"
            :input-props="{ autocomplete: 'current-password' }"
          />
        </n-form-item>
      </n-form>

      <div v-if="error" class="error-msg" role="alert">{{ error }}</div>

      <n-button
        type="primary"
        size="large"
        block
        :loading="loading"
        @click="doLogin"
        class="login-btn"
      >
        {{ ssoEnabled && !mobile ? '紧急管理员登录' : '登 录' }}
      </n-button>

      <template v-if="ssoEnabled">
        <div class="sso-divider"><span>或</span></div>
        <n-button size="large" block :loading="ssoLoading" @click="doSso" class="sso-btn">
          企业单点登录
        </n-button>
      </template>
    </div>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref, reactive } from 'vue'
import api from '../api.js'
import { useRouter, useRoute } from 'vue-router'
import { useAuthStore } from '../stores/auth.js'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()

const mobile = ref(true)
const phone = ref('')
const code = ref('')
const countdown = ref(0)
const sending = ref(false)
let timer
onUnmounted(() => clearInterval(timer))
async function sendCode() {
  if (sending.value || countdown.value) return
  error.value = ''
  sending.value = true
  try {
    await api.post('/auth/mobile/login/send', { phone: phone.value })
    countdown.value = 60
    timer = setInterval(() => { if (--countdown.value <= 0) clearInterval(timer) }, 1000)
  } catch (e) {
    error.value = e.response?.data?.detail || '验证码发送失败'
  } finally { sending.value = false }
}

const form = reactive({ username: '', password: '' })
const rules = {
  username: { required: true, message: '请输入用户名', trigger: 'blur' },
  password: { required: true, message: '请输入密码', trigger: 'blur' },
}
const error = ref('')
const loading = ref(false)
const ssoLoading = ref(false)
const ssoEnabled = ref(false)

if (auth.isLoggedIn) {
  router.replace(route.query.next || { name: 'home' })
}

onMounted(async () => {
  try {
    const { data } = await api.get('/auth/sso/config')
    ssoEnabled.value = !!data.enabled
    if (route.query.sso === '1') {
      await auth.completeSso()
      router.replace(route.query.next || { name: 'home' })
    }
  } catch (e) {
    if (route.query.sso === '1') error.value = '企业登录未完成，请重新尝试'
  }
})

function doSso() {
  ssoLoading.value = true
  const next = route.query.next || '/app/home'
  window.location.assign(`/api/auth/sso/login?next=${encodeURIComponent(next)}`)
}

async function doLogin() {
  if (loading.value) return
  if (mobile.value && (!phone.value.trim() || code.value.length !== 6)) { error.value = '请输入手机号和 6 位验证码'; return }
  if (!mobile.value && (!form.username || !form.password)) { error.value = '请输入用户名和密码'; return }
  error.value = ''
  loading.value = true
  try {
    const data = mobile.value ? await auth.login(phone.value, code.value, true) : await auth.login(form.username, form.password)
    if (data.must_change_password) {
      router.push({ name: 'change-password', query: { next: route.query.next || '/app/home' } })
    } else {
      router.push(route.query.next || { name: 'home' })
    }
  } catch (e) {
    const resp = e.response?.data
    error.value = resp?.detail || resp?.error || `登录失败 (${e.response?.status || '网络错误'})`
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-page {
  height: 100vh;
  height: 100dvh;
  overflow: auto;
  display: flex;
  padding: 24px 16px;
  color: #152641;
  background:
    radial-gradient(ellipse at 75% 110%, #067a9d52, transparent 55%),
    radial-gradient(ellipse at 24% 0%, #2352a780, transparent 60%),
    linear-gradient(#ffffff08 1px, transparent 1px) center / 48px 48px,
    linear-gradient(90deg, #ffffff08 1px, transparent 1px) center / 48px 48px,
    #0c1932;
}
.login-card {
  margin: auto;
  width: min(100%, 428px);
  min-width: 0;
  padding: 36px clamp(20px, 6vw, 40px);
  background: #fff;
  border-radius: 24px;
  box-shadow: 0 24px 72px #020b2266;
}
.brand-section { text-align: center; margin-bottom: 26px; }
.logo-mark {
  width: 52px;
  height: 52px;
  margin: 0 auto 14px;
  display: grid;
  place-items: center;
  border-radius: 16px;
  background: linear-gradient(135deg, #2455ed, #00acd3);
  box-shadow: 0 6px 16px #2563eb36;
  color: white;
  font-size: 28px;
  font-weight: 700;
}
.brand { margin: 0; font-size: 27px; line-height: 1.3; letter-spacing: -.6px; }
.sub { margin: 4px 0 0; color: #52647c; font-size: 14px; }
.login-modes {
  display: flex;
  padding: 4px;
  margin-bottom: 22px;
  background: #eff3f9;
  border-radius: 12px;
}
.login-modes button, .send-code {
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
}
.login-modes button {
  flex: 1;
  height: 38px;
  border: 0;
  border-radius: 9px;
  background: transparent;
  color: #52647c;
}
.login-modes button[aria-pressed=true] {
  background: white;
  color: #194fc8;
  box-shadow: 0 2px 6px #18356120;
}
.mobile-form { display: grid; gap: 8px; margin-bottom: 22px; }
.mobile-form label { font-weight: 500; font-size: 14px; }
.mobile-form label:not(:first-child) { margin-top: 8px; }
.login-card :deep(.n-input) {
  --n-height: 46px !important;
  --n-border-radius: 10px !important;
  --n-placeholder-color: #66758b !important;
  --n-text-color: #102342 !important;
  --n-border: 1px solid #b9c7da !important;
}
.code-row { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 10px; }
.code-row :deep(input) { letter-spacing: .14em; font-weight: 600; }
.send-code {
  min-width: clamp(104px, 30vw, 124px);
  border: 1px solid #83acf9;
  border-radius: 10px;
  background: #e9f2ff;
  color: #134bbb;
}
.send-code:hover:enabled { background: #dceaff; }
.send-code:disabled {
  cursor: not-allowed;
  background: #f0f4fa;
  border-color: #c4d1e2;
  color: #485e7c;
  opacity: 1;
}
small {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 5px;
  color: #52647c;
  font-size: 13px;
}
.error-msg { color: #b42318; margin-bottom: 12px; }
.login-btn {
  height: 48px;
  border-radius: 11px;
  font-size: 16px;
  font-weight: 600;
  background: linear-gradient(100deg, #204ed4, #1867df);
  box-shadow: 0 5px 14px #225bd52b;
}
.login-btn:hover { filter: brightness(.94); }
.sso-divider { text-align: center; color: #52647c; margin: 14px 0; }
.sso-btn { height: 46px; border-radius: 11px; }
@media (max-width: 360px) {
  .code-row { grid-template-columns: minmax(0, 1fr); }
  .send-code { height: 42px; }
}
</style>
