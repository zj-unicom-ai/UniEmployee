<!-- 个人档案：用户自述画像（称呼/职位/职责/偏好），保存后所有数字员工
     对话时默认加载该内容作为「当前用户信息」上下文。入口在右上角用户菜单。 -->
<template>
  <div class="profile-page">
    <div class="page-head">
      <div>
        <div class="page-title">个人档案</div>
        <div class="page-sub">填写的信息会在与所有数字员工对话时自动加载，让员工更了解你</div>
      </div>
    </div>

    <div class="profile-card">
      <div class="section-title">账号信息</div>
      <div class="account-row">
        <div class="account-item">
          <span class="label">用户名</span>
          <span class="value">{{ username }}</span>
        </div>
        <div class="account-item">
          <span class="label">所属部门</span>
          <span class="value">{{ orgName || '未分配（管理员在用户管理中设置）' }}</span>
        </div>
      </div>
    </div>

    <div class="profile-card" v-if="mobile">
      <div class="section-title">手机号验证</div>
      <p v-if="mobile.pending_suffix">预留手机号尾号 {{ mobile.pending_suffix }}，待本人验证</p>
      <p v-if="mobile.suffix">已验证尾号 {{ mobile.suffix }}。换号请联系管理员核验。</p>
      <p v-else-if="!mobile.enabled">短信服务尚未启用</p>
      <template v-else>
        <p>用于匹配知应本人工单。请在知应「我的账号」验证同一号码。</p>
        <n-space>
          <n-input v-model:value="phone" placeholder="本人手机号" :maxlength="16" />
          <n-button :disabled="busy || !phone" @click="submitPhone('send')">发送验证码</n-button>
          <n-input v-model:value="code" placeholder="6 位验证码" :maxlength="6" />
          <n-button :disabled="busy || code.length !== 6" type="primary" @click="submitPhone('verify')">验证手机号</n-button>
        </n-space>
      </template>
    </div>

    <div class="profile-card">
      <div class="section-title">个人画像</div>
      <div class="section-hint">由你自行维护，仅用于数字员工更好地服务你</div>
      <n-form label-placement="top" size="small">
        <n-form-item label="称呼 / 昵称">
          <n-input v-model:value="form.display_name" placeholder="希望数字员工怎么称呼你，如：王工、小张" :maxlength="30" />
        </n-form-item>
        <n-form-item label="职位">
          <n-input v-model:value="form.position" placeholder="如：产品经理、高级后端工程师" :maxlength="60" />
        </n-form-item>
        <n-form-item label="职责背景">
          <n-input v-model:value="form.duties" type="textarea" :rows="4" :maxlength="500" show-count placeholder="你的工作职责、专业领域，帮助员工判断你的专业程度与关注点" />
        </n-form-item>
        <n-form-item label="偏好与沟通风格">
          <n-input v-model:value="form.preferences" type="textarea" :rows="4" :maxlength="500" show-count placeholder="如：回复尽量简洁、直接给结论；技术细节可以展开讲；中文交流" />
        </n-form-item>
      </n-form>
      <div class="actions">
        <n-button type="primary" :loading="saving" @click="save">保存画像</n-button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useMessage } from 'naive-ui'
import api from '../api.js'

defineOptions({ name: 'ProfileView' })

const message = useMessage()
const username = ref('')
const orgName = ref('')
const saving = ref(false)
const form = reactive({ display_name: '', position: '', duties: '', preferences: '' })

async function load() {
  try {
    const { data } = await api.get('/me/profile')
    if (data.error) { message.error(data.error); return }
    username.value = data.username
    orgName.value = data.org_name || ''
    Object.assign(form, data.profile || {})
  } catch (e) {
    message.error('加载失败：' + e.message)
  }
}

async function save() {
  saving.value = true
  try {
    const { data } = await api.put('/me/profile', { ...form })
    if (data.error) { message.error('保存失败：' + data.error); return }
    message.success('已保存，下次对话即生效')
  } catch (e) {
    message.error('保存出错：' + e.message)
  } finally {
    saving.value = false
  }
}

const mobile = ref(null)
const phone = ref('')
const code = ref('')
const busy = ref(false)
async function submitPhone(action) {
  busy.value = true
  try {
    const path = '/auth/mobile'
    await api.post(path + '/' + action, { phone: phone.value, code: code.value })
    code.value = ''
    if (action === 'send') return message.success('验证码已发送，5 分钟内有效')
    phone.value = ''
    mobile.value = (await api.get(path)).data
    message.success('手机号已验证')
  } catch (e) {
    message.error(e.response?.data?.detail || '验证服务不可用')
  } finally {
    busy.value = false
  }
}
onMounted(async () => {
  await load()
  try { mobile.value = (await api.get('/auth/mobile')).data }
  catch { message.error('手机号状态读取失败') }
})
</script>

<style scoped>
.profile-page { padding: 24px 28px; overflow-y: auto; height: 100%; box-sizing: border-box; }
.page-head { margin-bottom: 20px; }
.page-title { font-size: 18px; font-weight: 600; color: #0f172a; }
.page-sub { font-size: 12px; color: #94a3b8; margin-top: 4px; }
.profile-card { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 18px 20px; margin-bottom: 16px; }
.section-title { font-size: 14px; font-weight: 600; color: #334155; }
.section-hint { font-size: 12px; color: #94a3b8; margin: 4px 0 14px; }
.account-row { display: flex; gap: 40px; margin-top: 12px; flex-wrap: wrap; }
.account-item { display: flex; flex-direction: column; gap: 4px; }
.account-item .label { font-size: 12px; color: #94a3b8; }
.account-item .value { font-size: 14px; color: #0f172a; font-weight: 500; }
.actions { margin-top: 8px; }
</style>
