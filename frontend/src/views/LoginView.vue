<!-- 登录页：手机号或密码登录，成功跳转后台首页，需改密时跳改密页 -->
<template>
  <div class="login-page">
    <!-- 装饰性背景 -->
    <div class="login-bg">
      <div class="glow glow-1"></div>
      <div class="glow glow-2"></div>
      <div class="grid-pattern"></div>
    </div>

    <div class="login-card">
      <div class="brand-section">
        <div class="logo-mark">U</div>
        <h1 class="brand gradient-text">UniEmployee</h1>
        <p class="sub">企业级数字员工平台</p>
      </div>

      <div class="login-modes">
        <button v-for="mode in [true,false]" :key="String(mode)" :aria-pressed="mobile === mode"
          @click="mobile = mode; error = ''">{{ mode ? '手机号登录' : '密码登录' }}</button>
      </div>
      <form v-if="mobile" @submit.prevent="doLogin" class="mobile-form">
        <n-input v-model:value="phone" size="large" placeholder="已登记的手机号"
          :input-props="{autocomplete:'tel', inputmode:'tel'}" :maxlength="16"/>
        <div class="code-row">
          <n-input v-model:value="code" size="large" placeholder="6 位验证码" :maxlength="6"
            :input-props="{autocomplete:'one-time-code', inputmode:'numeric'}"/>
          <n-button size="large" :disabled="!phone.trim() || countdown > 0" :loading="sending" @click="sendCode">
            {{ countdown ? countdown + ' 秒后重发' : '获取验证码' }}
          </n-button>
        </div>
        <small>首次登录将验证预留手机号</small>
        <button hidden type="submit">登录</button>
      </form>
      <n-form v-else ref="formRef" :model="form" :rules="rules" @keyup.enter="doLogin" class="login-form">
        <n-form-item path="username">
          <n-input
            v-model:value="form.username"
            placeholder="用户名"
            size="large"
            :input-props="{ autocomplete: 'username' }"
            clearable
          />
        </n-form-item>
        <n-form-item path="password">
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

      <div v-if="error" class="error-msg">{{ error }}</div>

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
.login-modes { display:flex; margin-bottom:22px; border-bottom:1px solid #334155 }
.login-modes button { flex:1; background:none; border:0; border-bottom:2px solid transparent; color:#94a3b8; cursor:pointer; padding:10px; font:inherit }
.login-modes button[aria-pressed=true] { color:#93c5fd; border-color:#60a5fa }
.mobile-form { display:grid; gap:16px; margin-bottom:20px; color:#94a3b8 }
.code-row { display:grid; grid-template-columns:minmax(0,1fr) auto; gap:10px }

.login-page {
  height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  overflow: hidden;
  background: #0f172a;
}

/* 背景装饰 */
.login-bg {
  position: absolute;
  inset: 0;
  pointer-events: none;
}
.glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(100px);
}
.glow-1 {
  width: 700px; height: 700px;
  top: -200px; left: 50%;
  transform: translateX(-50%);
  background: rgba(59,130,246,0.10);
}
.glow-2 {
  width: 500px; height: 500px;
  bottom: -200px; right: -100px;
  background: rgba(6,182,212,0.06);
}
.grid-pattern {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(255,255,255,0.03) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255,255,255,0.03) 1px, transparent 1px);
  background-size: 40px 40px;
}

/* 登录卡片 */
.login-card {
  position: relative;
  width: 400px;
  padding: 48px 40px 36px;
  background: #1e293b;
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: 24px;
  box-shadow: 0 32px 80px rgba(0,0,0,0.4);
  z-index: 1;
}

.brand-section {
  text-align: center;
  margin-bottom: 36px;
}
.logo-mark {
  width: 56px; height: 56px;
  border-radius: 16px;
  background: linear-gradient(135deg, #3b82f6, #06b6d4);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 26px;
  font-weight: 700;
  color: #fff;
  margin: 0 auto 20px;
  box-shadow: 0 0 32px rgba(59,130,246,0.3);
}
.brand {
  font-size: 26px;
  font-weight: 700;
  margin-bottom: 6px;
}
.sub {
  font-size: 14px;
  color: #64748b;
  line-height: 1.5;
}

.login-form {
  margin-bottom: 4px;
}

.error-msg {
  color: #f87171;
  font-size: 13px;
  text-align: center;
  margin-bottom: 12px;
  min-height: 20px;
}

.login-btn {
  margin-top: 8px;
  font-size: 15px;
  font-weight: 600;
  height: 46px;
  border-radius: 12px;
}
.login-btn:hover {
  box-shadow: 0 0 24px rgba(59,130,246,0.35);
}
.sso-divider { display: flex; align-items: center; gap: 12px; color: #64748b; font-size: 12px; margin: 20px 0; }
.sso-divider::before, .sso-divider::after { content: ''; height: 1px; background: rgba(148,163,184,.22); flex: 1; }
.sso-btn { height: 46px; border-radius: 12px; }

.tip {
  font-size: 12px;
  color: #475569;
  text-align: center;
  margin-top: 24px;
}
</style>
