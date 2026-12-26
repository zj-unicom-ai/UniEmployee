<!-- 员工详情 · 按租户管理 MCP 发布及桌面客户端接入 -->
<template>
  <div v-if="loading" class="hint">正在读取发布设置…</div>
  <n-result v-else-if="!saved" status="error" title="无法读取发布设置">
    <template #footer><n-button @click="load">重新加载</n-button></template>
  </n-result>
  <div v-else class="publication">
    <section class="editor">
      <div class="row">
        <div>
          <h2>对外发布 <n-tag size="small" :type="saved.enabled ? 'success' : 'default'" :bordered="false">
            {{ saved.enabled ? '已发布' : '未发布' }}
          </n-tag></h2>
          <p>允许桌面客户端通过 MCP 调用 {{ employee.name }}。</p>
        </div>
        <n-switch v-model:value="form.enabled" aria-label="对外发布" />
      </div>
      <n-alert v-if="saved.source === 'environment'" type="info" :show-icon="false">
        当前使用环境变量中的发布名单。首次保存后，此员工以页面设置为准。
      </n-alert>
      <div class="field">
        <h3>对外介绍</h3>
        <p>客户端根据这段介绍选择员工。留空使用员工角色，请勿填写内部信息。</p>
        <n-input v-model:value="form.description" type="textarea" maxlength="500" show-count
          :autosize="{ minRows: 3, maxRows: 6 }" :placeholder="employee.role || '说明适合交给这名员工的任务'" />
      </div>
      <div class="field">
        <h3>调用范围</h3>
        <n-radio-group v-model:value="form.audience" name="audience">
          <n-space>
            <n-radio value="assigned">所有有权使用该员工的账号</n-radio>
            <n-radio value="selected">指定用户或部门</n-radio>
          </n-space>
        </n-radio-group>
        <template v-if="form.audience === 'selected'">
          <n-select v-model:value="form.user_ids" multiple filterable clearable :options="users"
            placeholder="选择用户" />
          <n-select v-model:value="form.org_ids" multiple filterable clearable :options="orgs"
            placeholder="选择直属部门" />
          <p>满足任一项即可，不含子部门。管理员调用时也受此范围限制。</p>
        </template>
        <p>仅对当前租户生效。普通用户仍须先分配此员工。</p>
      </div>
      <div class="row skill">
        <div>
          <h3>允许下载专属 Skill</h3>
          <p>生成包含员工 ID、公开介绍和调用说明的 ZIP 包。使用时仍需个人令牌。</p>
        </div>
        <n-switch v-model:value="form.skill_enabled" aria-label="允许下载专属 Skill" :disabled="!form.enabled" />
      </div>
      <div class="row footer">
        <span class="hint">{{ dirty ? '有未保存的更改' : '保存后立即生效' }}</span>
        <n-space>
          <n-button :disabled="!dirty || saving" @click="reset">还原</n-button>
          <n-button :type="closing ? 'error' : 'primary'" :loading="saving"
            :disabled="!dirty" @click="save">{{ closing ? '停止发布' : '保存发布设置' }}</n-button>
        </n-space>
      </div>
    </section>
    <aside>
      <h2>桌面客户端接入</h2>
      <p v-if="!saved.enabled">开启并保存发布设置后，可复制配置、签发令牌或下载专属 Skill。</p>
      <p v-else-if="dirty">下方使用已保存的配置。</p>
      <h3>服务地址</h3>
      <code>{{ endpoint }}</code>
      <p>选择 Streamable HTTP。模板中的令牌占位符需替换为个人接入令牌。</p>
      <details><summary>查看 MCP 配置模板</summary><pre>{{ mcpConfig(endpoint) }}</pre></details>
      <n-button block :disabled="!saved.enabled" @click="copy">复制 MCP 配置模板</n-button>
      <n-button block type="primary" :disabled="!saved.enabled || !canIssue"
        @click="$router.push({ name: 'mcp-gateway', query: { employee: employee.id } })">为此员工签发令牌</n-button>
      <p v-if="saved.enabled && !canIssue">当前账号不在调用范围内，可由获授权的用户自行签发。</p>
      <div class="download">
        <n-button block :disabled="!saved.enabled || !saved.skill_enabled" @click="download">下载专属 Skill</n-button>
        <p>将解压后的员工文件夹放入桌面客户端的技能目录，保留其中的 SKILL.md。</p>
      </div>
    </aside>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useMessage } from 'naive-ui'
import api from '../../api.js'
import { downloadSkill, mcpConfig } from '../../utils/mcpGateway.js'

const props = defineProps({ employee: { type: Object, required: true } })
const path = `/admin/employees/${encodeURIComponent(props.employee.id)}/publication`
const message = useMessage()
const loading = ref(true)
const saving = ref(false)
const saved = ref(null)
const form = ref({})
const users = ref([])
const orgs = ref([])
const endpoint = ref('')
const canIssue = ref(false)
const dirty = computed(() => JSON.stringify(form.value) !== JSON.stringify(fields(saved.value)))
const closing = computed(() => saved.value?.enabled && !form.value.enabled)

function fields({ enabled, description, audience, user_ids, org_ids, skill_enabled }) {
  return { enabled, description, audience, user_ids: [...user_ids], org_ids: [...org_ids], skill_enabled }
}

function reset() {
  form.value = fields(saved.value)
}

async function load() {
  loading.value = true
  try {
    const [{ data }, { data: gateway }] = await Promise.all([api.get(path), api.get('/mcp-gateway/employees')])
    users.value = data.users
    orgs.value = data.orgs
    saved.value = data.publication
    endpoint.value = gateway.endpoint
    canIssue.value = gateway.items.some(e => e.id === props.employee.id)
    reset()
  } catch {
    saved.value = null
  } finally {
    loading.value = false
  }
}

async function save() {
  if (form.value.enabled && form.value.audience === 'selected' &&
      !form.value.user_ids.length && !form.value.org_ids.length) {
    message.warning('请至少选择一个用户或部门')
    return
  }
  if (closing.value && !window.confirm('停止发布后，现有令牌将无法调用此员工、查询历史任务或恢复审批。确认停止？')) return
  saving.value = true
  try {
    await api.put(path, form.value)
    message.success('发布设置已保存')
    await load()
  } catch (error) {
    const detail = error.response?.data?.detail
    message.error(typeof detail === 'string' ? detail : '保存失败，请检查发布设置')
  } finally {
    saving.value = false
  }
}

async function copy() {
  try {
    await navigator.clipboard.writeText(mcpConfig(endpoint.value))
    message.success('已复制配置模板，请替换令牌占位符')
  } catch {
    message.warning('请展开配置模板手动复制')
  }
}

async function download() {
  try { await downloadSkill(props.employee.id) }
  catch { message.error('下载失败，请刷新后检查发布状态') }
}

onMounted(load)
</script>

<style scoped>
.publication { display:grid; grid-template-columns:minmax(0, 1.55fr) minmax(300px, 1fr); gap:clamp(24px, 4vw, 60px); max-width:1100px; align-items:start; color:#0f172a; }
.row { display:flex; align-items:center; justify-content:space-between; gap:16px; }
h2, h3 { margin:0; font-weight:600; }
h2 { display:flex; align-items:center; gap:12px; font-size:16px; }
h3 { font-size:14px; }
p, .hint { margin:5px 0 0; color:#52657a; font-size:13px; line-height:1.65; }
.field, .skill, .footer { border-top:1px solid #e2e8f0; padding-top:18px; margin-top:20px; }
.field :is(.n-input,.n-select,.n-radio-group), .n-alert { margin-top:12px; }
aside { padding:20px; background:#f5f8fc; border-radius:10px; min-width:0; }
aside h3 { margin:20px 0 8px; }
code, pre { display:block; font-size:12px; overflow-wrap:anywhere; white-space:pre-wrap; color:#1e446c; }
code { background:white; border:1px solid #dbe5f0; padding:10px; border-radius:5px; }
aside .n-button, details { margin-top:12px; }
summary { font-size:13px; color:#2458b8; cursor:pointer; }
.download { border-top:1px solid #dbe5f0; margin-top:18px; padding-top:6px; }
@media (max-width: 980px) { .publication { grid-template-columns: minmax(0,1fr); } .footer { flex-wrap:wrap; } }
</style>
