<!-- 个人连接器：查看分配、完成个人授权并管理可用 MCP 工具。 -->
<template>
  <div class="connector-page">
    <header class="page-head">
      <div class="page-head-text">
        <h1 class="page-title">连接器</h1>
        <p class="page-sub">连接你的服务账号。个人授权由 UniEmployee 加密保管，也可供已配置该连接器的数字员工使用。</p>
      </div>
      <div class="page-head-actions">
        <n-button secondary :loading="loading" @click="load">刷新</n-button>
        <n-button v-if="auth.isAdmin" type="primary" @click="manageConnectors">管理连接器</n-button>
      </div>
    </header>

    <n-alert v-if="notice" :type="notice.type" :title="notice.title" class="notice">
      {{ notice.message }}
    </n-alert>

    <n-spin :show="loading">
      <section class="page-section">
        <div class="section-head">
          <h2>我的连接器</h2>
          <span class="section-count">{{ items.length }}</span>
        </div>
        <div v-if="items.length" class="row-list">
          <article v-for="item in items" :key="item.id" class="row-item">
            <span class="row-mark">{{ markText(item) }}</span>
            <div class="row-main">
              <div class="row-title-line">
                <strong>{{ item.name }}</strong>
                <n-tag v-if="item.access_revoked" size="small" round :bordered="false" type="warning">访问已撤销</n-tag>
                <n-tag v-else-if="item.direct_access" size="small" round :bordered="false">分配给你</n-tag>
                <n-tag v-else size="small" round :bordered="false" type="info">员工可用</n-tag>
              </div>
              <div class="row-meta">
                <span v-if="item.account">{{ item.account.name }} · {{ item.account.username }} · {{ item.account.department }}</span>
                <span v-else>{{ item.description || '远程 MCP 连接器' }}</span>
                <span v-if="item.direct_access">个人访问已授权</span>
                <span v-if="item.employees?.length">数字员工：{{ item.employees.join('、') }}</span>
                <span v-if="!item.access_revoked && !item.direct_access && !item.employees?.length">当前账号可用</span>
              </div>
            </div>
            <n-tag :type="statusType(item.status)" size="small" round :bordered="false">{{ statusLabel(item) }}</n-tag>
            <div class="row-actions">
              <n-button
                v-if="item.auth_methods?.includes('oauth') && !canUseTools(item)"
                type="primary" size="tiny"
                :disabled="!item.oauth_app_configured || !item.oauth_callback_url"
                :loading="busyId === item.id + ':oauth'"
                @click="connect(item)"
              >{{ item.status === 'reauthorization_required' || item.status === 'refresh_required' ? '重新连接' : '连接' }}</n-button>
              <n-button v-else-if="isManaged(item)" type="primary" size="tiny" @click="openDetails(item)">
                {{ item.has_credentials ? '重新绑定' : '立即绑定' }}
              </n-button>
              <n-button v-else-if="canUseTools(item)" size="tiny" secondary @click="openDetails(item)">测试工具</n-button>
              <n-button size="tiny" quaternary @click="openDetails(item)">详情</n-button>
            </div>
          </article>
        </div>
        <n-empty v-else-if="!loading" description="还没有分配给你的连接器" class="empty-box">
          <template #extra>
            <div class="empty-help">
              <span>管理员可以从资源中心把连接器分配给你。</span>
              <n-button v-if="auth.isAdmin" type="primary" size="small" @click="manageConnectors">前往管理</n-button>
            </div>
          </template>
        </n-empty>
      </section>
    </n-spin>

    <n-drawer v-model:show="detailsOpen" :width="680" placement="right">
      <n-drawer-content v-if="selected" :title="selected.name" closable>
        <div class="detail-intro">
          <div class="connector-mark large">{{ markText(selected) }}</div>
          <div class="detail-title">
            <strong>{{ selected.name }}</strong>
            <span>{{ selected.description || '远程 MCP 连接器' }}</span>
            <code>{{ selected.id }}</code>
          </div>
          <n-tag :type="statusType(selected.status)" size="small" round>{{ statusLabel(selected) }}</n-tag>
        </div>

        <section class="detail-section">
          <div class="section-heading">
            <h3>谁可以使用</h3>
            <span>{{ selected.direct_access ? '仅你' : '随数字员工开放' }}</span>
          </div>
          <p v-if="selected.direct_access" class="section-copy">管理员已将此连接器分配给你。其他成员需要单独分配并使用自己的服务账号授权。</p>
          <p v-else-if="selected.access_revoked" class="section-copy">访问已撤销。你仍可移除本账号保存的个人授权。</p>
          <p v-else class="section-copy">此连接器由已分配给你的数字员工提供。个人连接器分配与员工配置彼此独立。</p>
          <div v-if="selected.employees?.length" class="employee-tags">
            <n-tag v-for="employee in selected.employees" :key="employee" size="small" :bordered="false">{{ employee }}</n-tag>
          </div>
        </section>

        <section class="detail-section">
          <div class="section-heading">
            <h3>你的账号</h3>
            <span>{{ selected.connected_at ? `已连接 ${formatDate(selected.connected_at)}` : '每位成员使用自己的账号登录' }}</span>
          </div>
          <n-alert v-if="selected.automatic" type="info">企业身份自动匹配，无需个人绑定。匹配失败时请联系管理员检查身份目录。</n-alert>
          <div v-if="selected.scopes" class="account-meta">授权范围：{{ selected.scopes }}</div>
          <n-space v-if="isManaged(selected)" vertical>
            <div v-if="selected.account">已绑定 {{ [selected.account.name, selected.account.username, selected.account.department].filter(Boolean).join(' · ') }}</div>
            <n-alert v-if="selected.status === 'reauthorization_required'" type="warning">个人密钥已失效，请重新绑定。</n-alert>
            <a v-if="selected.key_url" :href="selected.key_url" target="_blank" rel="noopener noreferrer">去知应接入中心创建个人密钥 ↗</a>
            <n-input v-model:value="deskKey" type="password" autocomplete="new-password" :placeholder="selected.auth_methods.includes('managed') ? '粘贴业务系统个人密钥' : '粘贴知应个人密钥'" :disabled="!!busyId" @update:value="deskAccount = null" />
            <n-alert v-if="deskAccount" type="info" :title="selected.auth_methods.includes('managed') ? '请核对业务账号' : '请核对知应账号'">
              {{ [deskAccount.name, deskAccount.username, deskAccount.department].filter(Boolean).join(' · ') }}
            </n-alert>
            <n-button type="primary" :loading="busyId === selected.id + ':desk'" :disabled="!deskKey.trim()" @click="bindDesk(selected)">
              {{ deskAccount ? '确认绑定' : '验证账号' }}
            </n-button>
            <n-button v-if="selected.account && route.query.emp && canUseTools(selected)" @click="router.push({name:'chat',query:{emp:route.query.emp}})">返回对话</n-button>
          </n-space>
          <div class="auth-actions">
            <n-button
              v-if="selected.auth_methods?.includes('oauth')"
              type="primary"
              :disabled="!selected.oauth_app_configured || !selected.oauth_callback_url"
              :loading="busyId === selected.id + ':oauth'"
              @click="connect(selected)"
            >{{ selected.status === 'disconnected' ? '连接服务账号' : '重新授权' }}</n-button>
            <n-input
              v-if="selected.auth_methods?.includes('personal_access_token')"
              v-model:value="tokenDrafts[selected.id]"
              type="password"
              show-password-on="click"
              class="pat-input"
              placeholder="粘贴本人的访问令牌"
              autocomplete="new-password"
            />
            <n-button
              v-if="selected.auth_methods?.includes('personal_access_token')"
              type="primary"
              :disabled="!tokenDrafts[selected.id]"
              :loading="busyId === selected.id + ':pat'"
              @click="connectWithToken(selected)"
            >验证并连接</n-button>
            <n-button
              v-if="selected.has_credentials && !selected.automatic"
              quaternary
              type="error"
              :loading="busyId === selected.id + ':disconnect'"
              @click="disconnect(selected)"
            >{{ isManaged(selected) ? '解除绑定' : '移除个人授权' }}</n-button>
            <span v-if="!selected.access_revoked && !selected.auth_methods?.length" class="account-note">此连接器不需要个人登录。</span>
          </div>
          <n-alert v-if="selected.auth_methods?.includes('oauth') && !selected.oauth_callback_url" type="info" :show-icon="false" class="setup-alert">
            管理员需要先设置 CONNECTOR_OAUTH_REDIRECT_URI，之后才能启动 OAuth 授权。
          </n-alert>
          <n-alert v-if="auth.isAdmin && selected.auth_methods?.includes('oauth') && !selected.oauth_app_configured" type="warning" :show-icon="false" class="setup-alert">
            此服务还没有可用的 OAuth App。管理员可在下方填写 OAuth Client ID 和 Secret。
          </n-alert>
        </section>

        <section v-if="selected.auth_methods?.includes('oauth') && auth.isAdmin" class="detail-section admin-setup">
          <div class="section-heading">
            <h3>{{ selected.oauth_client_required ? `${selected.name} OAuth App` : `${selected.name} OAuth 配置` }}</h3>
            <span>管理员设置</span>
          </div>
          <div class="setup-fields">
            <n-input v-if="selected.oauth_client_required" v-model:value="oauthApps[selected.id].client_id" placeholder="OAuth Client ID" />
            <n-input
              v-if="selected.oauth_client_required"
              v-model:value="oauthApps[selected.id].client_secret"
              type="password"
              show-password-on="click"
              placeholder="OAuth Client Secret（加密保存）"
              autocomplete="new-password"
            />
            <n-button v-if="selected.oauth_client_required" :loading="busyId === selected.id + ':app'" @click="saveOAuthApp(selected)">保存 OAuth App</n-button>
            <n-button :loading="busyId === selected.id + ':discover'" @click="discoverService(selected)">检查 OAuth 服务发现</n-button>
          </div>
          <p v-if="!selected.oauth_client_required" class="setup-note">该服务支持动态 OAuth 客户端注册，首次登录时由 UniEmployee 自动完成。</p>
          <p v-if="selected.oauth_callback_url" class="setup-note">回调地址：<code>{{ selected.oauth_callback_url }}</code></p>
          <p v-if="oauthApps[selected.id]?.discovery" class="setup-note">发现授权服务 {{ oauthApps[selected.id].discovery.issuer }}；MCP 资源 {{ oauthApps[selected.id].discovery.resource }}。</p>
        </section>

        <section v-if="selected.auth_methods?.includes('oauth')" class="detail-section">
          <div class="section-heading">
            <h3>你的 AI 可以做什么</h3>
            <n-button size="small" secondary :loading="busyId === selected.id + ':tools'" :disabled="!canUseTools(selected)" @click="loadTools(selected)">
              {{ connectorTools[selected.id] ? '刷新工具' : '发现工具' }}
            </n-button>
          </div>
          <div v-if="connectorTools[selected.id]" class="tool-summary">
            {{ connectorTools[selected.id].count }} 项工具遵循连接器策略开放
          </div>
          <div v-if="connectorTools[selected.id]?.tools.length" class="tool-list">
            <article v-for="tool in connectorTools[selected.id].tools" :key="tool.name" class="tool-row">
              <div>
                <strong>{{ tool.title || tool.name }}</strong>
                <p>{{ tool.description || tool.name }}</p>
              </div>
              <n-button v-if="tool.read_only" size="small" :disabled="!canUseTools(selected)" @click="openToolTest(tool)">只读测试</n-button>
              <n-tag size="small" :type="tool.read_only ? 'success' : 'warning'" :bordered="false">
                {{ tool.read_only ? '只读' : '可写入' }}
              </n-tag>
            </article>
          </div>
          <n-empty v-else-if="!canUseTools(selected)" description="连接服务账号后可查看工具目录" />
          <n-empty v-else description="还没有读取工具目录" />
          <div v-if="testTool" class="tool-test">
            <strong>测试 {{ testTool.title || testTool.name }}</strong>
            <details><summary>参数格式及必填项</summary><pre>{{ JSON.stringify(testTool.input_schema, null, 2) }}</pre></details>
            <n-input v-model:value="testArguments" type="textarea" :rows="5" placeholder="输入 JSON 参数对象" />
            <n-button size="small" secondary :disabled="!canUseTools(selected)" :loading="busyId === selected.id + ':test'" @click="testSelectedTool(selected)">运行只读测试</n-button>
            <pre v-if="toolResults[selected.id]">{{ toolResults[selected.id] }}</pre>
          </div>
        </section>

        <section v-if="!selected.access_revoked" class="detail-section desktop-section">
          <div class="section-heading"><h3>桌面应用</h3><span>{{ selected.desktop_available ? '支持个人授权调用' : selected.direct_access ? '暂不支持此连接类型' : '需单独分配' }}</span></div>
          <p class="section-copy">
            {{ selected.desktop_available
              ? '此连接器已分配给你。桌面端接入后可使用你的 UniEmployee 登录会话调用，服务账号凭据继续由服务器保管。'
              : selected.direct_access
                ? '该连接器已分配给你，但当前桌面代理仅支持使用 OAuth 或个人访问令牌的远程 MCP。'
                : '员工配置只开放数字员工使用。若要从桌面应用调用，请管理员单独分配此连接器给你。' }}
          </p>
        </section>
      </n-drawer-content>
    </n-drawer>
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import api from '../api.js'
import { useAuthStore } from '../stores/auth.js'

defineOptions({ name: 'MyConnectorsView' })

const route = useRoute()
const router = useRouter()
const message = useMessage()
const auth = useAuthStore()
const loading = ref(false)
const items = ref([])
const busyId = ref('')
const callbackResult = ref('')
const selected = ref(null)
const detailsOpen = ref(false)
const tokenDrafts = ref({})
const deskKey = ref('')
const deskAccount = ref(null)
function clearDesk() {
  deskKey.value = ''
  deskAccount.value = null
}
watch(detailsOpen, open => { if (!open) clearDesk() })

function isManaged(item) {
  return item.auth_methods?.some(method => ['zhiying', 'managed'].includes(method))
}

async function bindDesk(item) {
  const token = deskKey.value.trim()
  if (!token || busyId.value) return
  const confirmId = deskAccount.value?.id
  busyId.value = item.id + ':desk'
  try {
    const { data } = await api.post('/connectors/' + encodeURIComponent(item.id) + (item.auth_methods.includes('managed') ? '/managed' : '/zhiying'), {
      token, confirm_id: confirmId,
    })
    if (!confirmId) {
      if (selected.value?.id === item.id && detailsOpen.value && deskKey.value.trim() === token) deskAccount.value = data.account
      return
    }
    clearDesk()
    delete connectorTools.value[item.id]
    delete toolResults.value[item.id]
    testTool.value = null
    message.success('已绑定账号 ' + data.account.username)
    await load()
  } catch (e) {
    deskAccount.value = null
    message.error(e.response?.data?.detail || '账号验证失败，请稍后重试')
  } finally {
    busyId.value = ''
  }
}
const oauthApps = ref({})
const connectorTools = ref({})
const toolResults = ref({})
const testTool = ref(null)
const testArguments = ref('{}')

function canUseTools(item) {
  return !item.access_revoked && (['connected', 'refresh_required'].includes(item.status) || (item.automatic && item.status === 'available'))
}

function openToolTest(tool) {
  testTool.value = tool
  testArguments.value = '{}'
  if (selected.value) delete toolResults.value[selected.value.id]
}

const notice = computed(() => {
  const result = callbackResult.value || route.query.oauth
  if (result === 'connected') return { type: 'success', title: '授权完成', message: '连接器已绑定到当前账号。' }
  if (result === 'denied') return { type: 'warning', title: '授权未完成', message: '你取消了服务端的授权请求。' }
  if (result === 'failed') return { type: 'error', title: '授权失败', message: '授权链接已失效或服务端未完成令牌交换，请重新发起授权。' }
  return null
})

function statusLabel(item) {
  if (item.access_revoked) return '待清理凭据'
  if (item.status === 'connected') return ['github_pat', 'personal_access_token'].includes(item.credential_type) ? 'PAT 已连接' : '已连接'
  if (item.status === 'available') return item.automatic ? '使用时自动匹配' : '无需个人登录'
  if (item.status === 'refresh_required') return '调用时自动续期'
  if (item.status === 'reauthorization_required') return item.automatic ? '请管理员检查授权' : '需要重新授权'
  return '未连接'
}

function statusType(status) {
  if (status === 'connected' || status === 'available') return 'success'
  if (status === 'reauthorization_required') return 'error'
  if (status === 'refresh_required') return 'warning'
  return 'default'
}

function markText(item) {
  const name = String(item.name || item.id || '?').trim()
  return name.slice(0, 1).toUpperCase()
}

function formatDate(value) {
  if (!value) return ''
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value) : new Intl.DateTimeFormat('zh-CN', { dateStyle: 'medium' }).format(date)
}

function openDetails(item) {
  clearDesk()
  testTool.value = null
  selected.value = item
  detailsOpen.value = true
}

function manageConnectors() {
  router.push({ name: 'resources', query: { tab: 'connectors' } })
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/connectors')
    items.value = data.items || []
    for (const item of items.value) {
      if (!oauthApps.value[item.id]) oauthApps.value[item.id] = { client_id: '', client_secret: '', callback_url: '', discovery: null }
    }
    for (const item of items.value) {
      if (auth.isAdmin && item.auth_methods?.includes('oauth')) {
        try {
          const { data: app } = await api.get(`/connectors/${encodeURIComponent(item.id)}/oauth-app`)
          oauthApps.value[item.id] = { ...oauthApps.value[item.id], ...app, client_secret: '' }
        } catch { /* 某连接器的管理员 OAuth 配置不可读时保留列表 */ }
      }
    }
    if (selected.value) {
      selected.value = items.value.find(item => item.id === selected.value.id) || null
      if (!selected.value) detailsOpen.value = false
    }
  } catch (error) {
    message.error(error.response?.data?.detail || '连接器列表读取失败')
  } finally {
    loading.value = false
  }
}

async function connect(item) {
  busyId.value = `${item.id}:oauth`
  try {
    const { data } = await api.post(`/connectors/${encodeURIComponent(item.id)}/oauth/start`)
    window.location.assign(data.authorization_url)
  } catch (error) {
    message.error(error.response?.data?.detail || '无法启动 OAuth 授权')
  } finally {
    busyId.value = ''
  }
}

async function connectWithToken(item) {
  const token = String(tokenDrafts.value[item.id] || '').trim()
  if (!token) return
  busyId.value = `${item.id}:pat`
  try {
    const { data } = await api.post(`/connectors/${encodeURIComponent(item.id)}/personal-access-token`, { token })
    tokenDrafts.value[item.id] = ''
    connectorTools.value[item.id] = { count: data.tools.length, tools: data.tools }
    message.success(`连接成功，发现 ${data.tools.length} 个可用工具`)
    await load()
  } catch (error) {
    message.error(error.response?.data?.detail || 'Token 验证失败')
  } finally {
    busyId.value = ''
  }
}

async function saveOAuthApp(item) {
  const draft = oauthApps.value[item.id] || {}
  busyId.value = `${item.id}:app`
  try {
    const { data } = await api.put(`/connectors/${encodeURIComponent(item.id)}/oauth-app`, {
      client_id: draft.client_id,
      client_secret: draft.client_secret || null,
    })
    oauthApps.value[item.id] = { ...draft, ...data, client_secret: '', discovery: draft.discovery }
    item.oauth_app_configured = true
    message.success('OAuth App 已安全保存；Client Secret 已加密')
  } catch (error) {
    message.error(error.response?.data?.detail || 'OAuth App 保存失败')
  } finally {
    busyId.value = ''
  }
}

async function discoverService(item) {
  busyId.value = `${item.id}:discover`
  try {
    const { data } = await api.post(`/connectors/${encodeURIComponent(item.id)}/discover`)
    oauthApps.value[item.id].discovery = data
    message.success(`${item.name} OAuth 服务发现成功`)
  } catch (error) {
    message.error(error.response?.data?.detail || '服务发现失败')
  } finally {
    busyId.value = ''
  }
}

async function loadTools(item) {
  busyId.value = `${item.id}:tools`
  try {
    const { data } = await api.get(`/connectors/${encodeURIComponent(item.id)}/tools`)
    connectorTools.value[item.id] = data
    testTool.value = null
    await load()
    message.success(`已读取 ${data.count} 项按策略开放的工具`)
  } catch (error) {
    message.error(error.response?.data?.detail || '读取 MCP 工具目录失败')
  } finally {
    busyId.value = ''
  }
}

async function testSelectedTool(item) {
  if (!testTool.value || !canUseTools(item)) return
  let args
  try {
    args = JSON.parse(testArguments.value)
    if (!args || Array.isArray(args) || typeof args !== 'object') throw new Error()
  } catch {
    message.error('参数必须是有效的 JSON 对象')
    return
  }
  const missing = (testTool.value.input_schema?.required || []).filter(key => !(key in args))
  if (missing.length) {
    message.error(`缺少必填参数：${missing.join('、')}`)
    return
  }
  delete toolResults.value[item.id]
  busyId.value = `${item.id}:test`
  try {
    const { data } = await api.post(`/connectors/${encodeURIComponent(item.id)}/tools/${encodeURIComponent(testTool.value.name)}/test`, { arguments: args })
    toolResults.value[item.id] = data.result
    message.success('只读工具调用成功')
  } catch (error) {
    message.error(error.response?.data?.detail || '工具调用失败')
  } finally {
    busyId.value = ''
  }
}

async function disconnect(item) {
  if (!window.confirm(`移除“${item.name}”在 UniEmployee 中保存的个人授权？这不会撤销服务商账号上的授权。`)) return
  busyId.value = `${item.id}:disconnect`
  try {
    await api.delete(`/connectors/${encodeURIComponent(item.id)}/oauth`)
    delete connectorTools.value[item.id]
    delete toolResults.value[item.id]
    testTool.value = null
    clearDesk()
    message.success('个人授权已移除')
    await load()
  } catch (error) {
    message.error(error.response?.data?.detail || '移除个人授权失败')
  } finally {
    busyId.value = ''
  }
}

onMounted(async () => {
  callbackResult.value = String(route.query.oauth || '')
  await load()
  const target = items.value.find(item => item.id === route.query.bind)
  if (target) openDetails(target)
  if (route.query.oauth) {
    const query = { ...route.query }
    delete query.oauth
    delete query.reason
    router.replace({ query })
  }
})
</script>

<style scoped>
.connector-page { height: 100%; overflow-y: auto; padding: 24px 28px 48px; color: #0f172a; font-family: var(--font-sans); }

/* ---------- 页头 ---------- */
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; margin-bottom: 18px; }
.page-head-text { min-width: 0; }
.page-title { margin: 0; font-size: 20px; font-weight: 700; color: #0f172a; letter-spacing: -0.01em; }
.page-sub { margin: 6px 0 0; max-width: 720px; font-size: 13px; color: #64748b; line-height: 1.6; }
.page-head-actions { display: flex; gap: 8px; flex-shrink: 0; }
.notice { margin: 0 0 18px; }

/* ---------- 分区 ---------- */
.page-section { margin-bottom: 28px; }
.section-head { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
.section-head h2 { margin: 0; font-size: 15px; font-weight: 600; color: #0f172a; }
.section-count { padding: 1px 8px; border-radius: 999px; background: #f1f5f9; color: #64748b; font-size: 11px; font-weight: 600; }

/* ---------- 行式列表 ---------- */
.row-list { background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04); }
.row-item { display: flex; align-items: center; gap: 14px; padding: 14px 18px; border-bottom: 1px solid #f1f5f9; transition: background 0.15s ease; }
.row-item:last-child { border-bottom: 0; }
.row-item:hover { background: #f8fafc; }
.row-mark {
  width: 40px; height: 40px;
  border-radius: 11px;
  display: grid; place-items: center;
  flex-shrink: 0;
  background: linear-gradient(135deg, #3b82f6, #06b6d4);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
}
.row-main { flex: 1; min-width: 0; }
.row-title-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.row-title-line strong { min-width: 0; overflow: hidden; color: #0f172a; font-size: 14px; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.row-meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 6px; color: #64748b; font-size: 12px; }
.row-actions { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
/* ---------- 抽屉详情 ---------- */
.detail-intro { display: flex; align-items: center; gap: 14px; padding: 4px 0 20px; }
.connector-mark { display: grid; place-items: center; flex-shrink: 0; width: 44px; height: 44px; border-radius: 12px; background: linear-gradient(135deg, #3b82f6, #06b6d4); color: #fff; font-size: 17px; font-weight: 700; }
.connector-mark.large { flex: 0 0 52px; width: 52px; height: 52px; font-size: 20px; }
.detail-title { display: flex; flex: 1; flex-direction: column; gap: 4px; min-width: 0; }
.detail-title strong { color: #0f172a; font-size: 18px; font-weight: 700; }
.detail-title span { color: #64748b; font-size: 13px; line-height: 1.6; }
.detail-title code { color: #94a3b8; font-family: var(--font-mono); font-size: 11px; }
.detail-section { padding: 20px 0; border-top: 1px solid #f1f5f9; }
.section-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 12px; }
.section-heading h3 { margin: 0; color: #0f172a; font-size: 15px; font-weight: 600; }
.section-heading > span { color: #64748b; font-size: 13px; }
.section-copy { margin: 0; color: #64748b; font-size: 13px; line-height: 1.7; }
.employee-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; }
.account-meta { margin: 0 0 12px; color: #64748b; font-size: 12px; line-height: 1.6; }
.auth-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.pat-input { flex: 1 1 100%; }
.account-note { color: #64748b; font-size: 13px; }
.setup-alert { margin-top: 12px; }
.admin-setup { background: #f8fafc; }
.setup-fields { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
.setup-note { margin: 9px 0 0; color: #64748b; font-size: 12px; line-height: 1.6; overflow-wrap: anywhere; }
.setup-note code { color: #334155; font-family: var(--font-mono); }
.tool-summary { margin: -4px 0 12px; color: #94a3b8; font-size: 12px; }
.tool-list { border-top: 1px solid #f1f5f9; }
.tool-row { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 12px 0; border-bottom: 1px solid #f1f5f9; }
.tool-row strong { color: #0f172a; font-size: 13px; font-weight: 600; }
.tool-row p { margin: 4px 0 0; color: #64748b; font-size: 12px; line-height: 1.5; }
.tool-test { display: flex; flex-direction: column; align-items: flex-start; gap: 10px; margin-top: 14px; }
.tool-test pre { width: 100%; max-height: 220px; overflow: auto; margin: 0; padding: 11px; border: 1px solid #f1f5f9; border-radius: 8px; background: #f8fafc; color: #334155; font-family: var(--font-mono); font-size: 11px; white-space: pre-wrap; overflow-wrap: anywhere; }
.desktop-section { padding-bottom: 6px; }

/* ---------- 空态 ---------- */
.empty-box { padding: 36px 0; background: #fff; border: 1px dashed #e2e8f0; border-radius: 14px; }
.empty-help { display: flex; align-items: center; flex-direction: column; gap: 12px; color: #94a3b8; font-size: 13px; }

@media (max-width: 720px) {
  .connector-page { padding: 16px 14px 32px; }
  .page-head { flex-direction: column; }
  .row-item { flex-wrap: wrap; }
  .detail-intro { align-items: flex-start; flex-wrap: wrap; }
  .detail-intro > .n-tag { margin-left: 66px; }
  .setup-fields { grid-template-columns: 1fr; }
}
</style>
