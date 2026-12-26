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
        <n-button type="primary" @click="issueOpen = true">新建接入令牌</n-button>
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
          <n-button type="primary" size="small" @click="issueOpen = true">新建一个</n-button>
        </template>
      </n-empty>
    </n-spin>

    <n-modal v-model:show="issueOpen" preset="card" title="新建接入令牌" class="issue-modal">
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
      </div>
      <template #footer>
        <div class="issue-footer">
          <n-button @click="issueOpen = false">取消</n-button>
          <n-button type="primary" :loading="issuing" :disabled="!issueDraft.scopes.length" @click="issue">签发</n-button>
        </div>
      </template>
    </n-modal>

    <n-modal v-model:show="revealOpen" preset="card" title="令牌已签发" class="reveal-modal">
      <n-alert type="warning" :show-icon="false" class="reveal-alert">
        这是唯一一次能看到完整令牌的机会，关闭后不会再显示。请立即复制并粘贴到第三方客户端。
      </n-alert>
      <div class="reveal-token-row">
        <code class="reveal-token">{{ revealedToken }}</code>
        <n-button size="small" @click="copyText(revealedToken)">复制</n-button>
      </div>
      <template #footer>
        <n-button type="primary" @click="revealOpen = false">我已保存，关闭</n-button>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useMessage } from 'naive-ui'
import api from '../api.js'

defineOptions({ name: 'McpGatewayView' })

const message = useMessage()
const loading = ref(false)
const items = ref([])
const pending = ref([])
const deciding = ref('')
const busyId = ref('')

const issueOpen = ref(false)
const issuing = ref(false)
const issueDraft = ref({ client_name: '', scopes: [] })

const revealOpen = ref(false)
const revealedToken = ref('')

const endpointUrl = computed(() => `${location.origin}/mcp/agent`)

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

function copyText(text) {
  navigator.clipboard?.writeText(text).then(
    () => message.success('已复制'),
    () => message.error('复制失败，请手动选中复制'),
  )
}

async function load() {
  loading.value = true
  try {
    const [tokens, approvals] = await Promise.all([
      api.get('/mcp-gateway/tokens'),
      api.get('/mcp-gateway/approvals'),
    ])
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
    })
    revealedToken.value = data.token
    issueOpen.value = false
    revealOpen.value = true
    issueDraft.value = { client_name: '', scopes: [] }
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

onMounted(load)
</script>

<style scoped>
.gateway-page { max-width: 1120px; margin: 0 auto; padding: 12px 8px 40px; color: #102238; }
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
.token-list { border-top: 1px solid #e7ebf0; }
.token-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; min-height: 76px; padding: 14px 4px; border-bottom: 1px solid #e7ebf0; }
.token-summary { min-width: 0; }
.token-title-line { display: flex; align-items: center; gap: 9px; }
.token-title-line strong { color: #102238; font-size: 15px; font-weight: 650; }
.token-meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 6px; color: #8795a5; font-size: 12px; }
.issue-form { display: flex; flex-direction: column; gap: 16px; }
.issue-footer { display: flex; justify-content: flex-end; gap: 8px; }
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
