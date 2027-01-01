<!-- MCP 网关：把 UniEmployee 自身的连接器能力，以 /mcp/agent 的形式开放给
     第三方 MCP 客户端（Claude Code / Cursor / 自研桌面 OpenCode 壳）接入。
     与“连接器”页的方向正好相反——那边管理“UniEmployee 去消费谁”，
     这里管理“谁可以来消费 UniEmployee”。 -->
<template>
  <div class="gateway-page">
    <header class="gw-head">
      <div class="gw-head-text">
        <h1 class="gw-title">MCP 网关</h1>
        <p class="gw-sub">
          让 Claude Code、Cursor 或自研桌面客户端等第三方 MCP 工具，
          调用已开放的数字员工和连接器。令牌仅你本人可见一次，撤销立即生效。
        </p>
      </div>
      <div class="gw-head-actions">
        <n-button secondary :loading="loading" @click="load">刷新</n-button>
        <n-button type="primary" @click="openIssue()">新建接入令牌</n-button>
      </div>
    </header>

    <!-- 概览 -->
    <nav class="gw-tiles">
      <div v-for="t in summaryTiles" :key="t.key" class="gw-tile">
        <span class="tile-icon" :style="{ color: t.color, background: t.soft }">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" v-html="t.icon"></svg>
        </span>
        <span class="tile-body">
          <span class="tile-count">{{ t.count }}</span>
          <span class="tile-label">{{ t.label }}</span>
        </span>
      </div>
    </nav>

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
      <!-- 待审批 -->
      <section v-if="pending.length" class="gw-section">
        <div class="section-head">
          <h2>数字员工待审批</h2>
          <span class="section-count warn">{{ pending.length }}</span>
        </div>
        <div class="row-list pending">
          <article v-for="item in pending" :key="item.approval_id" class="row-item">
            <div class="row-main">
              <div class="row-title-line">
                <strong>{{ item.employee_id }} 请求执行 {{ item.tool }}</strong>
              </div>
              <div class="row-meta">
                <span>{{ item.approval_id }}</span>
                <span>{{ formatDate(item.expires_at) }} 前有效</span>
              </div>
              <pre class="args-preview">{{ JSON.stringify(item.args, null, 2) }}</pre>
            </div>
            <div class="row-actions">
              <n-button :disabled="!!deciding" @click="decide(item, 'reject')">拒绝</n-button>
              <n-button type="primary" :disabled="!!deciding" @click="decide(item, 'approve')">批准</n-button>
            </div>
          </article>
        </div>
      </section>

      <!-- 可接入员工 -->
      <section class="gw-section">
        <div class="section-head">
          <h2>可接入的数字员工</h2>
          <span class="section-count">{{ employees.length }}</span>
        </div>
        <p class="section-hint">UniEmployee 桌面端登录同一平台后，可直接在对话里指定员工，无需另填令牌。第三方 Agent 需先签发调用令牌并配置 MCP。</p>
        <div v-if="employees.length" class="card-grid">
          <article v-for="employee in employees" :key="employee.id" class="emp-card">
            <div class="card-top">
              <span class="emp-mark">{{ employee.name.slice(0,1) }}</span>
              <div class="card-title">
                <div class="card-name">{{ employee.name }}</div>
                <code class="card-id">{{ employee.id }}</code>
              </div>
            </div>
            <p class="card-desc">{{ employee.description || '暂无描述' }}</p>
            <div class="card-acts">
              <n-button size="tiny" quaternary @click="copyExample(employee.id)">复制调用示例</n-button>
              <n-button v-if="employee.skill_enabled" size="tiny" quaternary @click="download(employee.id)">下载 Skill</n-button>
              <n-button size="tiny" type="primary" @click="openIssue(employee.id)">签发令牌</n-button>
            </div>
          </article>
        </div>
        <div v-else-if="!loading" class="empty-plain">暂无可接入的员工，请联系管理员检查发布范围和员工分配。</div>
      </section>

      <!-- 接入令牌 -->
      <section class="gw-section">
        <div class="section-head">
          <h2>接入令牌</h2>
          <span class="section-count">{{ items.length }}</span>
        </div>
        <div v-if="items.length" class="row-list">
          <article v-for="item in items" :key="item.id" class="row-item">
            <span class="token-mark">{{ (item.client_name || '未').slice(0,1).toUpperCase() }}</span>
            <div class="row-main">
              <div class="row-title-line">
                <strong>{{ item.client_name || '未命名接入' }}</strong>
                <n-tag v-if="item.revoked_at" size="small" :bordered="false" type="error" round>已撤销</n-tag>
                <n-tag v-else-if="isExpired(item.expires_at)" size="small" :bordered="false" type="warning" round>已过期</n-tag>
                <n-tag v-else size="small" :bordered="false" type="success" round>生效中</n-tag>
              </div>
              <div class="row-meta">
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
        <n-empty v-else-if="!loading" description="还没有签发过接入令牌" class="empty-box">
          <template #extra>
            <n-button type="primary" size="small" @click="openIssue()">新建一个</n-button>
          </template>
        </n-empty>
      </section>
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

const ICON_PATHS = {
  employees: '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
  tokens: '<circle cx="7.5" cy="15.5" r="5.5"/><path d="M21 2l-9.6 9.6"/><path d="M15.5 7.5l3 3L22 7l-3-3"/>',
  pending: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 3"/>',
}

const activeTokenCount = computed(() => items.value.filter(item => !item.revoked_at && !isExpired(item.expires_at)).length)
const summaryTiles = computed(() => [
  { key: 'employees', label: '可接入员工', count: employees.value.length, color: '#2563eb', soft: '#eff6ff', icon: ICON_PATHS.employees },
  { key: 'tokens', label: '生效中令牌', count: activeTokenCount.value, color: '#7c3aed', soft: '#f5f3ff', icon: ICON_PATHS.tokens },
  { key: 'pending', label: '待审批', count: pending.value.length, color: '#d97706', soft: '#fffbeb', icon: ICON_PATHS.pending },
])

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
.gateway-page { height: 100%; overflow-y: auto; padding: 24px 28px 48px; }

/* ---------- 页头 ---------- */
.gw-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; margin-bottom: 18px; }
.gw-head-text { min-width: 0; }
.gw-title { font-size: 20px; font-weight: 700; color: #0f172a; letter-spacing: -0.01em; }
.gw-sub { margin-top: 6px; max-width: 720px; font-size: 13px; color: #64748b; line-height: 1.6; }
.gw-head-actions { display: flex; gap: 8px; flex-shrink: 0; }

/* ---------- 概览 ---------- */
.gw-tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 16px; }
.gw-tile {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(15,23,42,0.04);
}
.tile-icon { width: 40px; height: 40px; border-radius: 11px; display: grid; place-items: center; flex-shrink: 0; }
.tile-body { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.tile-count { font-size: 20px; font-weight: 700; color: #0f172a; line-height: 1.15; }
.tile-label { font-size: 12px; color: #64748b; }

/* ---------- 网关地址 ---------- */
.endpoint-card {
  padding: 16px;
  margin-bottom: 24px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15,23,42,0.04);
}
.endpoint-row { display: flex; align-items: center; gap: 10px; }
.endpoint-label { flex-shrink: 0; color: #475569; font-size: 13px; font-weight: 600; }
.endpoint-value {
  min-width: 0;
  overflow: hidden;
  padding: 5px 10px;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #f8fafc;
  color: #0f172a;
  font-family: var(--font-mono);
  font-size: 13px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.endpoint-hint { margin: 10px 0 0; color: #94a3b8; font-size: 12px; line-height: 1.6; }

/* ---------- 分区 ---------- */
.gw-section { margin-bottom: 28px; }
.section-head { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
.section-head h2 { font-size: 15px; font-weight: 600; color: #0f172a; }
.section-count { padding: 1px 8px; border-radius: 999px; background: #f1f5f9; color: #64748b; font-size: 11px; font-weight: 600; }
.section-count.warn { background: #fffbeb; color: #b45309; }
.section-hint { margin: -4px 0 14px; color: #94a3b8; font-size: 12px; line-height: 1.6; }

/* ---------- 员工卡片 ---------- */
.card-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px; }
.emp-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15,23,42,0.04);
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}
.emp-card:hover { transform: translateY(-2px); border-color: #cbd5e1; box-shadow: 0 12px 28px -10px rgba(15,23,42,0.16); }
.card-top { display: flex; align-items: center; gap: 10px; }
.emp-mark {
  width: 36px; height: 36px;
  border-radius: 10px;
  display: grid; place-items: center;
  background: linear-gradient(135deg, #3b82f6, #06b6d4);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
  flex-shrink: 0;
}
.card-title { flex: 1; min-width: 0; }
.card-name { font-size: 14px; font-weight: 600; color: #0f172a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.card-id {
  display: block;
  margin-top: 2px;
  font-family: var(--font-mono);
  font-size: 11px;
  color: #94a3b8;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-desc {
  flex: 1;
  font-size: 13px;
  color: #64748b;
  line-height: 1.6;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.card-acts { display: flex; flex-wrap: wrap; gap: 4px; padding-top: 10px; border-top: 1px solid #f1f5f9; }

/* ---------- 行式列表（待审批 / 令牌） ---------- */
.row-list { background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; box-shadow: 0 1px 2px rgba(15,23,42,0.04); }
.row-list.pending { border-color: #fde68a; }
.row-item { display: flex; align-items: center; gap: 14px; padding: 14px 18px; border-bottom: 1px solid #f1f5f9; transition: background 0.15s ease; }
.row-item:last-child { border-bottom: 0; }
.row-item:hover { background: #f8fafc; }
.row-list.pending .row-item { align-items: flex-start; }
.row-main { flex: 1; min-width: 0; }
.row-title-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.row-title-line strong { color: #0f172a; font-size: 14px; font-weight: 600; }
.row-meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 6px; color: #64748b; font-size: 12px; }
.row-actions { display: flex; gap: 8px; flex-shrink: 0; }
.token-mark {
  width: 40px; height: 40px;
  border-radius: 11px;
  display: grid; place-items: center;
  background: linear-gradient(135deg, #8b5cf6, #6366f1);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
  flex-shrink: 0;
}
.args-preview {
  max-height: 220px;
  overflow: auto;
  margin: 10px 0 0;
  padding: 12px;
  background: #f8fafc;
  border: 1px solid #f1f5f9;
  border-radius: 10px;
  font-family: var(--font-mono);
  font-size: 12px;
  line-height: 1.6;
  color: #475569;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

/* ---------- 空态 ---------- */
.empty-box { padding: 36px 0; background: #fff; border: 1px dashed #e2e8f0; border-radius: 14px; }
.empty-plain { padding: 28px; text-align: center; color: #94a3b8; font-size: 13px; background: #fff; border: 1px dashed #e2e8f0; border-radius: 14px; }

/* ---------- 弹窗 ---------- */
.issue-form { display: flex; flex-direction: column; gap: 16px; }
.issue-footer { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; }
.reveal-alert { margin-bottom: 14px; }
.reveal-token-row { display: flex; align-items: center; gap: 10px; }
.reveal-token { overflow-wrap: anywhere; flex: 1; padding: 10px; border-radius: 8px; background: #f8fafc; border: 1px solid #e2e8f0; color: #0f172a; font-size: 13px; }

@media (max-width: 720px) {
  .gateway-page { padding: 16px 14px 32px; }
  .gw-head { flex-direction: column; }
  .endpoint-row { flex-wrap: wrap; }
  .endpoint-value { max-width: 100%; }
  .row-item { flex-wrap: wrap; }
}
</style>
