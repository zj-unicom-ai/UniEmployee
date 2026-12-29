<!-- MCP 网关：把 UniEmployee 自身的连接器能力，以 /mcp/agent 的形式开放给
     第三方 MCP 客户端（Claude Code / Cursor / 自研桌面 OpenCode 壳）接入。
     与“连接器”页的方向正好相反——那边管理“UniEmployee 去消费谁”，
     这里管理“谁可以来消费 UniEmployee”。 -->
<template>
  <div class="gateway-page">
    <header class="page-heading">
      <div>
        <h2>MCP 网关</h2>
        <p>
          让 Claude Code、Cursor 或自研桌面客户端等第三方 MCP 工具，
          调用已开放的数字员工和连接器。令牌仅你本人可见一次，撤销立即生效。
        </p>
      </div>
      <div class="heading-actions">
        <n-button secondary :loading="loading" @click="load">刷新</n-button>
        <n-button type="primary" @click="openIssue()">新建接入令牌</n-button>
      </div>
    </header>

    <section class="endpoint-card">
      <div class="endpoint-row">
        <span class="endpoint-label">网关地址</span>
        <code class="endpoint-value">{{ endpointUrl }}</code>
        <n-button size="small" quaternary @click="copyText(endpointUrl)">复制</n-button>
      </div>
      <p class="endpoint-hint">
        在第三方客户端里把上面的地址配置为远程 MCP Server，鉴权方式选择
        Bearer Token，粘贴下方新建的令牌即可。
      </p>
    </section>

    <n-spin :show="loading">
      <section v-if="pending.length" class="approval-list">
        <h3>数字员工待审批 · {{ pending.length }}</h3>
        <article v-for="item in pending" :key="item.approval_id" class="token-row">
          <div class="token-summary">
            <strong>{{ item.employee_id }} 请求执行 {{ item.tool }}</strong>
            <div class="token-meta">
              <span>{{ item.approval_id }}</span>
              <span>{{ formatDate(item.expires_at) }} 前有效</span>
            </div>
            <pre>{{ JSON.stringify(item.args, null, 2) }}</pre>
          </div>
          <div class="heading-actions">
            <n-button :disabled="!!deciding" @click="decide(item, 'reject')">拒绝</n-button>
            <n-button type="primary" :disabled="!!deciding" @click="decide(item, 'approve')">批准</n-button>
          </div>
        </article>
      </section>
      <section class="employee-list">
        <h3>可接入的数字员工</h3>
        <p class="endpoint-hint">UniEmployee 桌面端登录同一平台后，可直接在对话里指定员工，无需另填令牌。第三方 Agent 需先签发调用令牌并配置 MCP。</p>
        <p v-if="!loading && !employees.length" class="endpoint-hint">暂无可接入的员工，请联系管理员检查发布范围和员工分配。</p>
        <article v-for="employee in employees" :key="employee.id" class="token-row">
          <div class="token-summary">
            <strong>{{ employee.name }}</strong> <code>{{ employee.id }}</code>
            <div class="description">{{ employee.description }}</div>
          </div>
          <div class="heading-actions">
            <n-button size="small" @click="copyExample(employee.id)">复制调用示例</n-button>
            <n-button v-if="employee.skill_enabled" size="small" @click="download(employee.id)">下载 Skill</n-button>
            <n-button size="small" secondary type="primary" @click="openIssue(employee.id)">签发令牌</n-button>
          </div>
        </article>
      </section>
      <h3>接入令牌</h3>
      <div v-if="items.length" class="token-list">
        <article v-for="item in items" :key="item.id" class="token-row">
          <div class="token-summary">
            <div class="token-title-line">
              <strong>{{ item.client_name || '未命名接入' }}</strong>
              <n-tag v-if="item.revoked_at" size="small" :bordered="false" type="error" round>已撤销</n-tag>
              <n-tag v-else-if="isExpired(item.expires_at)" size="small" :bordered="false" type="warning" round>已过期</n-tag>
              <n-tag v-else size="small" :bordered="false" type="success" round>生效中</n-tag>
            </div>
            <div class="token-meta">
              <span>权限：{{ item.scopes }}</span>
              <span v-if="item.employee_ids?.length">授权员工：{{ item.employee_ids.map(employeeLabel).join('、') }}</span>
              <span>签发于 {{ formatDate(item.created_at) }}</span>
              <span>到期 {{ formatDate(item.expires_at) }}</span>
              <span v-if="item.last_used_at">最近使用 {{ formatDate(item.last_used_at) }}</span>
              <span v-else>尚未使用</span>
            </div>
          </div>
          <n-button
            quaternary
            type="error"
            :disabled="!!item.revoked_at"
            :loading="busyId === item.id"
            @click="revoke(item)"
          >撤销</n-button>
        </article>
      </div>
      <n-empty v-else-if="!loading" description="还没有签发过接入令牌">
        <template #extra>
          <n-button type="primary" size="small" @click="openIssue()">新建一个</n-button>
        </template>
      </n-empty>
    </n-spin>

    <n-modal v-model:show="issueOpen" preset="card" title="新建接入令牌" class="issue-modal" style="width: min(520px, 94vw)">
      <div class="issue-form">
        <n-input
          v-model:value="issueDraft.client_name"
          placeholder="给这次接入起个名字，例如 Claude Code"
          maxlength="128"
        />
        <n-checkbox-group v-model:value="issueDraft.scopes">
          <n-space vertical>
            <n-checkbox value="mcp:read" label="检索连接器（search_capabilities）" />
            <n-checkbox value="mcp:write" label="执行连接器（execute_capability，可写操作）" />
            <n-checkbox value="employee:read" label="查看已开放的数字员工和技能简介" />
            <n-checkbox value="employee:invoke" label="调用数字员工（含查看、追问、查询与取消任务）" />
          </n-space>
        </n-checkbox-group>
        <div v-if="needsEmployees">
          <strong>授权员工</strong>
          <n-select v-model:value="issueDraft.employee_ids" :options="employeeOptions" multiple
            filterable clearable placeholder="选择此客户端可以访问的员工" style="margin-top:8px" />
          <p class="endpoint-hint">{{ employees.length ? '此令牌只对选中的员工有效。后续发布的员工不会自动加入。' : '当前没有可选员工，请先检查发布范围和分配。' }}</p>
        </div>
      </div>
      <template #footer>
        <div class="issue-footer">
          <n-button @click="issueOpen = false">取消</n-button>
          <n-button type="primary" :loading="issuing" :disabled="!issueDraft.scopes.length || (needsEmployees && !issueDraft.employee_ids.length)" @click="issue">签发</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal v-model:show="revealOpen" preset="card" title="令牌已签发" class="reveal-modal" style="width: min(560px, 94vw)" @after-leave="revealedToken = ''">
      <n-alert type="warning" :show-icon="false" class="reveal-alert">
        这是唯一一次能看到完整令牌的机会，关闭后不会再显示。请立即复制并粘贴到第三方客户端。
      </n-alert>
      <div class="reveal-token-row">
        <code class="reveal-token">{{ revealedToken }}</code>
        <n-button size="small" @click="copyText(revealedToken)">复制</n-button>
      </div>
      <template #footer>
        <div class="issue-footer">
          <n-button @click="copyText(mcpConfig(endpointUrl, revealedToken))">复制 MCP 配置（含令牌）</n-button>
          <n-button type="primary" @click="revealOpen = false">我已保存，关闭</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useMessage } from 'naive-ui'
import api from '../api.js'
import { useRoute, useRouter } from 'vue-router'
import { downloadSkill, mcpConfig } from '../utils/mcpGateway.js'

defineOptions({ name: 'McpGatewayView' })

const message = useMessage()
const loading = ref(false)
const items = ref([])
const pending = ref([])
const deciding = ref('')
const busyId = ref('')

const issueOpen = ref(false)
const issuing = ref(false)
const route = useRoute()
const router = useRouter()
const employees = ref([])
const employeeOptions = computed(() => employees.value.map(e => ({
  label: `${e.name} (${e.id})`, value: e.id,
})))
const issueDraft = ref({ client_name: '', scopes: [], employee_ids: [] })
const needsEmployees = computed(() => issueDraft.value.scopes.some(s => s.startsWith('employee:')))

function employeeLabel(id) {
  return employees.value.find(e => e.id === id)?.name || `${id}（当前不可用）`
}

function openIssue(employeeId) {
  issueDraft.value = { client_name: '', scopes: employeeId ? ['employee:invoke'] : [],
    employee_ids: employeeId ? [employeeId] : [] }
  issueOpen.value = true
}

async function download(id) {
  try { await downloadSkill(id) }
  catch { message.error('下载失败，请刷新后检查员工授权') }
}

const revealOpen = ref(false)
const revealedToken = ref('')

const endpointUrl = ref(`${location.origin}/mcp/agent`)

function formatDate(value) {
  if (!value) return '—'
  const date = new Date(value.replace(' ', 'T'))
  return Number.isNaN(date.getTime())
    ? String(value)
    : new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium', timeStyle: 'short' }).format(date)
}

function isExpired(value) {
  if (!value) return false
  const date = new Date(value.replace(' ', 'T'))
  return !Number.isNaN(date.getTime()) && date.getTime() <= Date.now()
}

function copyExample(id) {
  copyText(`请用 UniEmployee 的 get_employee 确认员工 ID ${JSON.stringify(id)}，再调用 invoke_employee 请该员工简短介绍能处理的任务。若任务未完成，使用 get_employee_run 查询，不重复提交。请返回员工的实际答复。`)
}

function copyText(text) {
  if (!navigator.clipboard) {
    message.warning('浏览器无法访问剪贴板，请手动复制令牌')
    return
  }
  navigator.clipboard.writeText(text).then(
    () => message.success('已复制'),
    () => message.error('复制失败，请手动选中复制'),
  )
}

async function load() {
  loading.value = true
  try {
    const [tokens, approvals, catalog] = await Promise.all([
      api.get('/mcp-gateway/tokens'),
      api.get('/mcp-gateway/approvals'),
      api.get('/mcp-gateway/employees'),
    ])
    employees.value = catalog.data.items
    endpointUrl.value = catalog.data.endpoint
    items.value = tokens.data.items || []
    pending.value = approvals.data.items || []
  } catch (error) {
    message.error(error.response?.data?.detail || '网关信息读取失败')
  } finally {
    loading.value = false
  }
}

async function decide(item, decision) {
  if (decision === 'approve' && !window.confirm(`确认允许 ${item.employee_id} 执行 ${item.tool}？`)) return
  deciding.value = item.approval_id
  try {
    await api.post(`/approvals/${encodeURIComponent(item.approval_id)}/decision`, { decision })
    message.success('审批已处理，请在发起任务的客户端查询结果')
  } catch (error) {
    const detail = error.response?.data?.detail
    message.error(typeof detail === 'string' ? detail : '审批提交失败，请刷新后重试')
  } finally {
    await load()
    deciding.value = ''
  }
}

async function issue() {
  issuing.value = true
  try {
    const { data } = await api.post('/mcp-gateway/tokens', {
      client_name: issueDraft.value.client_name.trim(),
      scopes: issueDraft.value.scopes,
      employee_ids: needsEmployees.value ? issueDraft.value.employee_ids : [],
    })
    revealedToken.value = data.token
    issueOpen.value = false
    revealOpen.value = true
    issueDraft.value = { client_name: '', scopes: [], employee_ids: [] }
    await load()
  } catch (error) {
    message.error(error.response?.data?.detail || '签发失败')
  } finally {
    issuing.value = false
  }
}

async function revoke(item) {
  if (!window.confirm(`撤销“${item.client_name || '未命名接入'}”？撤销后该客户端会立即无法再调用网关。`)) return
  busyId.value = item.id
  try {
    await api.delete(`/mcp-gateway/tokens/${encodeURIComponent(item.id)}`)
    message.success('已撤销')
    await load()
  } catch (error) {
    message.error(error.response?.data?.detail || '撤销失败')
  } finally {
    busyId.value = ''
  }
}

onMounted(async () => {
  await load()
  const id = route.query.employee
  if (typeof id === 'string') {
    if (employees.value.some(e => e.id === id)) openIssue(id)
    else message.warning('该员工当前不可用，请检查授权')
    router.replace({ name: 'mcp-gateway' })
  }
})
</script>

<style scoped>
.gateway-page { height:100%; overflow-y:auto; max-width: 1120px; margin: 0 auto; padding: 12px 8px 40px; color: #102238; }
.page-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; margin-bottom: 24px; }
.page-heading h2 { margin: 0; color: #102238; font-size: 24px; font-weight: 680; letter-spacing: -.025em; }
.page-heading p { max-width: 680px; margin: 8px 0 0; color: #6f7e91; font-size: 14px; line-height: 1.65; }
.heading-actions { display: flex; gap: 8px; flex-shrink: 0; }
.endpoint-card { padding: 16px; margin-bottom: 24px; border: 1px solid #e1e7ee; border-radius: 10px; background: #fafbfd; }
.endpoint-row { display: flex; align-items: center; gap: 10px; }
.endpoint-label { flex-shrink: 0; color: #52657a; font-size: 13px; font-weight: 600; }
.endpoint-value { overflow: hidden; padding: 4px 8px; border-radius: 6px; background: #fff; color: #21374d; font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.endpoint-hint { margin: 10px 0 0; color: #8491a0; font-size: 12px; line-height: 1.6; }
.gateway-page h3 { margin: 0 0 12px; font-size: 16px; }
.approval-list { margin-bottom: 24px; }
.approval-list .token-row { align-items: flex-start; flex-wrap: wrap; }
.approval-list pre { max-height: 220px; overflow: auto; margin: 10px 0 0; padding: 12px; background: #f5f7fa; white-space: pre-wrap; overflow-wrap: anywhere; }
.employee-list { margin-bottom: 28px; }
.employee-list code { margin-left: 6px; color: #64748b; font-size: 12px; }
.description { color: #52657a; margin-top: 4px; overflow-wrap: anywhere; }
.employee-list .token-row { flex-wrap: wrap; }
.employee-list .token-summary { flex: 1 1 240px; }
.token-list { border-top: 1px solid #e7ebf0; }
.token-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; min-height: 76px; padding: 14px 4px; border-bottom: 1px solid #e7ebf0; }
.token-summary { min-width: 0; }
.token-title-line { display: flex; align-items: center; gap: 9px; }
.token-title-line strong { color: #102238; font-size: 15px; font-weight: 650; }
.token-meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 6px; color: #8795a5; font-size: 12px; }
.issue-form { display: flex; flex-direction: column; gap: 16px; }
.issue-footer { display: flex; flex-wrap:wrap; justify-content: flex-end; gap: 8px; }
.reveal-alert { margin-bottom: 14px; }
.reveal-token-row { display: flex; align-items: center; gap: 10px; }
.reveal-token { overflow-wrap: anywhere; flex: 1; padding: 10px; border-radius: 7px; background: #f5f7fa; color: #21374d; font-size: 13px; }
@media (max-width: 720px) {
  .gateway-page { padding: 4px 0 24px; }
  .page-heading { align-items: flex-start; flex-direction: column; }
  .endpoint-row { flex-wrap: wrap; }
  .endpoint-value { max-width: 100%; }
}
</style>
