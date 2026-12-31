<!-- 连接器管理（管理员）：独立于资源中心，对齐 OpenWork Den 的
     「Your Connections」管理侧思路——一行一个连接器，状态用中性标签呈现，
     操作收敛成当前状态下唯一有意义的那个按钮，而不是一排常驻按钮。
     数据与写入接口完全复用既有的 /admin/connectors/*，未改动任何后端契约。 -->
<template>
  <div class="connector-admin-page">
    <header class="page-heading">
      <div>
        <h2>连接器管理</h2>
        <p>把外部 MCP 服务接入组织，再分配给指定成员。成员在「连接器」页用自己的账号完成授权。</p>
      </div>
      <div class="heading-actions">
        <n-input v-model:value="filter" clearable size="small" placeholder="按名称筛选" style="width:190px" />
        <n-button secondary :loading="loading" @click="load">刷新</n-button>
        <n-button type="primary" @click="openRemoteMcpModal">+ 添加远程 MCP</n-button>
      </div>
    </header>

    <n-spin :show="loading">
      <div v-if="filteredConnectors.length" class="connector-list">
        <article v-for="item in filteredConnectors" :key="item.id" class="connector-row">
          <div class="connector-mark">{{ markText(item) }}</div>
          <div class="connector-summary">
            <div class="connector-title-line">
              <strong>{{ item.name }}</strong>
            </div>
            <p class="connector-url">{{ item.id }}</p>
            <p v-if="item.description" class="connector-desc">{{ item.description }}</p>
          </div>
          <div class="connector-actions">
            <n-button size="small" secondary @click="openConnectorAssignments(item)">分配成员</n-button>
            <n-button size="small" secondary @click="openEditModal(item)">编辑</n-button>
            <n-button size="small" quaternary type="error" @click="removeConnector(item)">删除</n-button>
          </div>
        </article>
      </div>
      <n-empty v-else-if="!loading" description="还没有连接器">
        <template #extra>
          <n-button type="primary" size="small" @click="openRemoteMcpModal">添加一个</n-button>
        </template>
      </n-empty>
    </n-spin>

    <!-- 添加远程 MCP -->
    <n-modal v-model:show="remoteMcpModalShow" preset="card" title="添加远程 MCP" style="width:560px;max-width:92vw">
      <n-form label-placement="top" size="small">
        <n-form-item label="连接器名称">
          <n-input v-model:value="remoteMcpForm.name" placeholder="例如 Notion、Linear 或内部知识库" />
        </n-form-item>
        <n-form-item label="MCP 地址">
          <n-input v-model:value="remoteMcpForm.url" placeholder="https://mcp.example.com/mcp" />
        </n-form-item>
        <n-form-item label="说明">
          <n-input v-model:value="remoteMcpForm.description" type="textarea" :rows="2" placeholder="说明这个连接器提供什么能力" />
        </n-form-item>
        <n-form-item label="用户认证">
          <n-select v-model:value="remoteMcpForm.authType" :options="[
            { label: 'OAuth 2.0 授权', value: 'oauth2' },
            { label: '个人访问令牌（UniConnect 等）', value: 'personal_access_token' },
          ]" />
        </n-form-item>
        <n-alert type="info" :show-icon="false">
          <span v-if="remoteMcpForm.authType === 'personal_access_token'">成员在「我的连接器」中分别绑定本人的网关令牌。请勿使用共享令牌。</span>
          <span v-else>每位成员分别登录授权。</span>
          初始策略只开放 MCP 服务标记为只读的工具。
        </n-alert>
      </n-form>
      <template #footer>
        <n-space>
          <n-button @click="remoteMcpModalShow = false">取消</n-button>
          <n-button type="primary" :loading="remoteMcpSaving" @click="saveRemoteMcp">添加连接器</n-button>
        </n-space>
      </template>
    </n-modal>

    <!-- 编辑连接器（高级配置 JSON） -->
    <n-modal v-model:show="editModalShow" preset="card" title="编辑连接器" style="width:640px;max-width:92vw">
      <n-form label-placement="left" :label-width="80" size="small">
        <n-form-item label="名称"><n-input v-model:value="editForm.name" placeholder="显示名称" /></n-form-item>
        <n-form-item label="描述"><n-input v-model:value="editForm.description" type="textarea" :rows="2" /></n-form-item>
        <n-form-item label="配置 JSON">
          <n-input
            v-model:value="editForm.config"
            type="textarea"
            :rows="6"
            placeholder='{"transport":"stdio","command":"...","args":[...]} 或 {"transport":"http","url":"https://.../mcp","auth_type":"oauth2","oauth_scopes":"..."}'
          />
        </n-form-item>
      </n-form>
      <template #footer>
        <n-space>
          <n-button @click="editModalShow = false">取消</n-button>
          <n-button type="primary" @click="saveEdit">保存</n-button>
        </n-space>
      </template>
    </n-modal>

    <!-- 分配成员 -->
    <n-modal
      v-model:show="assignmentModalShow"
      preset="card"
      :title="`分配连接器 · ${assignmentTarget?.name || ''}`"
      style="width:560px;max-width:92vw"
    >
      <p class="assign-hint">勾选的用户可以在「连接器」页绑定自己的服务账号，并在桌面端通过个人授权调用。此分配不会修改数字员工的连接器配置。</p>
      <n-spin :show="assignmentLoading">
        <div v-if="assignmentUsers.length" class="connector-assignment-list">
          <div v-for="user in assignmentUsers" :key="user.id" class="connector-assignment-item">
            <n-checkbox v-model:checked="user.granted" :disabled="user.status !== 'active' && !user.granted">
              <span class="assign-name">{{ user.username }}</span>
              <span class="assign-id">{{ user.org_name || '未设置部门' }}{{ user.status === 'active' ? '' : ' · 已停用' }}</span>
            </n-checkbox>
          </div>
        </div>
        <n-empty v-else description="当前租户没有可分配的启用用户" />
      </n-spin>
      <template #footer>
        <n-space>
          <n-button @click="assignmentModalShow = false">取消</n-button>
          <n-button type="primary" :disabled="assignmentLoading" :loading="assignmentSaving" @click="saveConnectorAssignments">保存分配</n-button>
        </n-space>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { useMessage } from 'naive-ui'
import api from '../api.js'
import { useAuthStore } from '../stores/auth.js'

defineOptions({ name: 'ConnectorAdminView' })

const message = useMessage()
const auth = useAuthStore()

const loading = ref(false)
const connectors = ref([])
const filter = ref('')

const filteredConnectors = computed(() => {
  const query = filter.value.trim().toLowerCase()
  return connectors.value.filter(item =>
    !query || `${item.name || ''} ${item.id || ''} ${item.description || ''}`.toLowerCase().includes(query))
})

function markText(item) {
  return String(item.name || item.id || '?').trim().slice(0, 1).toUpperCase()
}

async function load() {
  loading.value = true
  try {
    const { data } = await api.get('/admin/catalog')
    connectors.value = data.connectors || []
  } catch (error) {
    message.error(error.response?.data?.detail || '连接器列表读取失败')
  } finally {
    loading.value = false
  }
}

// ---- 添加远程 MCP ----
const remoteMcpModalShow = ref(false)
const remoteMcpSaving = ref(false)
const remoteMcpForm = reactive({ name: '', url: '', description: '', authType: 'oauth2' })

function openRemoteMcpModal() {
  remoteMcpForm.authType = 'oauth2'
  remoteMcpForm.name = ''
  remoteMcpForm.url = ''
  remoteMcpForm.description = ''
  remoteMcpModalShow.value = true
}

async function saveRemoteMcp() {
  const name = remoteMcpForm.name.trim()
  const url = remoteMcpForm.url.trim()
  if (!name || !url) {
    message.warning('请填写连接器名称和 MCP 地址')
    return
  }
  try {
    if (new URL(url).protocol !== 'https:') {
      message.error('远程 MCP 地址必须使用 HTTPS')
      return
    }
  } catch {
    message.error('MCP 地址格式无效')
    return
  }
  remoteMcpSaving.value = true
  try {
    await api.post('/admin/connectors', {
      name,
      description: remoteMcpForm.description.trim(),
      config: {
        transport: 'http',
        url,
        auth_type: remoteMcpForm.authType,
        tool_policy: { mode: 'read_only' },
      },
    })
    message.success('远程 MCP 已添加；现在可以分配给成员')
    remoteMcpModalShow.value = false
    await load()
  } catch (error) {
    message.error('添加失败：' + (error.response?.data?.detail || error.response?.data?.error || error.message))
  } finally {
    remoteMcpSaving.value = false
  }
}

// ---- 编辑 ----
const editModalShow = ref(false)
const editTarget = ref(null)
const editForm = reactive({ name: '', description: '', config: '' })

async function openEditModal(item) {
  editTarget.value = item
  editForm.name = item.name || ''
  editForm.description = item.description || ''
  try {
    const { data } = await api.get(`/admin/connectors/${encodeURIComponent(item.id)}`)
    const cfg = data.config
    editForm.config = typeof cfg === 'string' ? cfg : JSON.stringify(cfg ?? {}, null, 2)
  } catch {
    editForm.config = ''
  }
  editModalShow.value = true
}

async function saveEdit() {
  if (!editTarget.value) return
  let config
  try {
    config = editForm.config ? JSON.parse(editForm.config) : {}
  } catch {
    message.error('配置 JSON 格式错误')
    return
  }
  try {
    await api.put(`/admin/connectors/${encodeURIComponent(editTarget.value.id)}`, {
      name: editForm.name,
      description: editForm.description,
      config,
    })
    message.success('已更新')
    editModalShow.value = false
    await load()
  } catch (error) {
    message.error('保存失败：' + (error.response?.data?.detail || error.message))
  }
}

async function removeConnector(item) {
  if (!window.confirm(`删除连接器“${item.name}”？已分配给成员的授权也会被清除。`)) return
  try {
    await api.delete(`/admin/connectors/${encodeURIComponent(item.id)}`)
    message.success('已删除')
    await load()
  } catch (error) {
    message.error('删除失败：' + (error.response?.data?.detail || error.message))
  }
}

// ---- 分配成员 ----
const assignmentModalShow = ref(false)
const assignmentLoading = ref(false)
const assignmentSaving = ref(false)
const assignmentTarget = ref(null)
const assignmentUsers = ref([])

async function openConnectorAssignments(connector) {
  assignmentTarget.value = connector
  assignmentModalShow.value = true
  assignmentLoading.value = true
  assignmentUsers.value = []
  try {
    const [{ data: allUsers }, { data: assigned }] = await Promise.all([
      api.get('/admin/users'),
      api.get(`/admin/connectors/${encodeURIComponent(connector.id)}/assignments`),
    ])
    const tenantId = String(auth.user?.tenant_id || 'default')
    const granted = new Set(assigned.user_ids || [])
    assignmentUsers.value = (allUsers || [])
      .filter(user => String(user.tenant_id || 'default') === tenantId)
      .map(user => ({ ...user, granted: granted.has(user.id) }))
  } catch (error) {
    assignmentModalShow.value = false
    message.error('读取连接器分配失败：' + (error.response?.data?.detail || error.message))
  } finally {
    assignmentLoading.value = false
  }
}

async function saveConnectorAssignments() {
  if (!assignmentTarget.value) return
  assignmentSaving.value = true
  try {
    const user_ids = assignmentUsers.value.filter(user => user.granted).map(user => user.id)
    await api.put(`/admin/connectors/${encodeURIComponent(assignmentTarget.value.id)}/assignments`, { user_ids })
    message.success(`已分配给 ${user_ids.length} 位用户`)
    assignmentModalShow.value = false
    await load()
  } catch (error) {
    message.error('保存分配失败：' + (error.response?.data?.detail || error.message))
  } finally {
    assignmentSaving.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.connector-admin-page { max-width: 1120px; margin: 0 auto; padding: 12px 8px 40px; color: #102238; }
.page-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; margin-bottom: 24px; flex-wrap: wrap; }
.page-heading h2 { margin: 0; color: #102238; font-size: 24px; font-weight: 680; letter-spacing: -.025em; }
.page-heading p { max-width: 640px; margin: 8px 0 0; color: #6f7e91; font-size: 14px; line-height: 1.65; }
.heading-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; flex-wrap: wrap; }
.connector-list { border-top: 1px solid #e7ebf0; }
.connector-row { display: grid; grid-template-columns: 44px minmax(0, 1fr) auto; align-items: center; gap: 16px; min-height: 84px; padding: 14px 4px; border-bottom: 1px solid #e7ebf0; }
.connector-mark { display: grid; place-items: center; width: 44px; height: 44px; border: 1px solid #e1e7ee; border-radius: 12px; background: #fff; color: #20364d; font-size: 19px; font-weight: 700; }
.connector-summary { min-width: 0; }
.connector-title-line { display: flex; align-items: center; gap: 9px; }
.connector-title-line strong { overflow: hidden; color: #102238; font-size: 15px; font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.connector-url { overflow: hidden; margin: 4px 0 0; color: #68798c; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }
.connector-desc { margin: 4px 0 0; color: #8795a5; font-size: 12px; line-height: 1.5; }
.connector-actions { display: flex; align-items: center; gap: 6px; flex-shrink: 0; }
.assign-hint { margin: 0 0 14px; color: #64748b; font-size: 13px; line-height: 1.65; }
.connector-assignment-list { max-height: 420px; overflow: auto; border-top: 1px solid #e8edf3; }
.connector-assignment-item { padding: 11px 4px; border-bottom: 1px solid #e8edf3; }
.assign-name { display: inline-block; min-width: 150px; color: #172033; font-weight: 600; }
.assign-id { color: #94a3b8; font-size: 12px; }
@media (max-width: 720px) {
  .connector-admin-page { padding: 4px 0 24px; }
  .connector-row { grid-template-columns: 1fr; gap: 10px; }
  .connector-actions { justify-content: flex-start; }
}
</style>
