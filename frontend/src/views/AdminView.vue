<!-- 员工管理：分两类展示
     - 定制型数字员工（custom）：独立模块化开发，有专属工作台
     - 编排型数字员工（composed）：通过资源编排（技能/工具/知识库/SOP/连接器）
       页面化配置，卡片点击进详情页配置 -->
<template>
  <div class="emp-list-page">
    <header class="page-head">
      <div class="page-head-text">
        <h1 class="page-title">员工管理</h1>
        <p class="page-sub">编排型：页面配置技能 / 工具 / 知识库 / SOP / 连接器 · 定制型：独立模块化专属工作台</p>
      </div>
      <div class="page-head-actions">
        <n-button type="primary" @click="openNew">+ 新建员工</n-button>
      </div>
    </header>

    <div v-if="loading" class="page-empty">加载中…</div>
    <template v-else>
      <!-- 定制型数字员工：独立模块化开发，专属工作台入口 -->
      <section v-if="customEmployees.length" class="emp-section">
        <div class="section-head">
          <h2>定制型数字员工</h2>
          <span class="section-count">{{ customEmployees.length }}</span>
        </div>
        <p class="section-hint">独立模块化开发，点击卡片进入专属工作台</p>
        <div class="card-grid">
          <article v-for="e in customEmployees" :key="e.id" class="emp-card custom-card" @click="goCustomWorkspace(e)">
            <div class="card-top">
              <span class="emp-mark custom-mark">{{ (e.name || '?').slice(0, 1) }}</span>
              <div class="card-title">
                <div class="card-name">{{ e.name }}</div>
                <code class="card-id">{{ e.id }}</code>
              </div>
              <n-tag size="small" round :bordered="false" :color="{ color: '#f5f3ff', textColor: '#7c3aed', borderColor: '#f5f3ff' }">定制</n-tag>
            </div>
            <p class="card-desc">{{ e.role || '未设置角色' }}</p>
            <div class="card-meta">
              <code class="card-model">{{ e.model || '未设置模型' }}</code>
            </div>
            <div class="card-acts">
              <span class="card-enter">进入工作台 →</span>
              <span class="card-btns">
                <n-button size="tiny" quaternary @click.stop="goQuickPrompts(e.id)">快捷问法</n-button>
                <n-button size="tiny" :type="e.mcp_published ? 'success' : 'primary'"
                  @click.stop="router.push({ name: 'employee-publication', params: { id: e.id } })">
                  {{ e.mcp_published ? '已发布 · 管理' : '发布与集成' }}
                </n-button>
              </span>
            </div>
          </article>
        </div>
      </section>

      <!-- 编排型数字员工：资源编排配置 -->
      <section v-if="composedEmployees.length" class="emp-section">
        <div class="section-head">
          <h2>编排型数字员工</h2>
          <span class="section-count">{{ composedEmployees.length }}</span>
        </div>
        <p class="section-hint">通过资源编排（技能 / 工具 / 知识库 / SOP / 连接器）页面化配置</p>
        <div class="card-grid">
          <article v-for="e in composedEmployees" :key="e.id" class="emp-card composed-card" @click="goDetail(e.id)">
            <div class="card-top">
              <span class="emp-mark composed-mark">{{ (e.name || '?').slice(0, 1) }}</span>
              <div class="card-title">
                <div class="card-name">{{ e.name }}</div>
                <code class="card-id">{{ e.id }}</code>
              </div>
              <n-tag size="small" round :bordered="false" :color="{ color: '#eff6ff', textColor: '#2563eb', borderColor: '#eff6ff' }">编排</n-tag>
            </div>
            <p class="card-desc">{{ e.role || '未设置角色' }}</p>
            <div class="card-meta">
              <code class="card-model">{{ e.model || '未设置模型' }}</code>
            </div>
            <div class="card-stats">
              <span>技能 {{ (e.skills || []).length }}</span>
              <span>工具 {{ (e.tools || []).length }}</span>
              <span>知识库 {{ (e.kbs || []).length }}</span>
              <span>SOP {{ (e.sops || []).length }}</span>
              <span>连接器 {{ (e.connectors || []).length }}</span>
            </div>
            <div class="card-acts">
              <span class="card-enter">配置详情 →</span>
              <span class="card-btns">
                <n-button size="tiny" quaternary @click.stop="goQuickPrompts(e.id)">快捷问法</n-button>
                <n-button size="tiny" :type="e.mcp_published ? 'success' : 'primary'"
                  @click.stop="router.push({ name: 'employee-publication', params: { id: e.id } })">
                  {{ e.mcp_published ? '已发布 · 管理' : '发布与集成' }}
                </n-button>
              </span>
            </div>
          </article>
        </div>
      </section>

      <div v-if="!employees.length" class="page-empty">暂无员工，点击右上角「新建员工」创建</div>
    </template>

    <!-- 新建弹窗：只填基础信息，创建后跳详情页继续配置资源（新建员工默认为编排型） -->
    <n-modal v-model:show="showNew" preset="card" title="新建编排型员工" style="width: 560px">
      <n-form label-placement="left" :label-width="90" size="small">
        <n-form-item label="名称 *" required>
          <n-input v-model:value="form.name" placeholder="如：小苏" />
        </n-form-item>
        <n-form-item label="角色">
          <n-input v-model:value="form.role" placeholder="如：售前售后客服" />
        </n-form-item>
        <n-form-item label="模型">
          <n-input v-model:value="form.model" placeholder="openai:deepseek-v4-flash" />
        </n-form-item>
        <n-form-item label="运行后端">
          <n-select v-model:value="form.backend" :options="backendOptions" />
        </n-form-item>
        <n-form-item label="人设">
          <n-input v-model:value="form.persona" type="textarea" :rows="4" placeholder="描述该员工的身份、语气与工作原则…" />
        </n-form-item>
      </n-form>
      <template #footer>
        <div class="modal-footer">
          <n-button @click="showNew = false">取消</n-button>
          <n-button type="primary" :loading="creating" @click="createEmp">创建并配置</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import api from '../api.js'
import { routeNameForEmployee } from '../utils/employeeRoutes.js'

defineOptions({ name: 'AdminView' })

const router = useRouter()
const message = useMessage()

const backendOptions = [
  { label: 'state（默认，标准工具后端）', value: 'state' },
  { label: 'local_shell（数据分析沙箱）', value: 'local_shell' },
]

const employees = ref([])
const loading = ref(false)
const showNew = ref(false)
const creating = ref(false)
const form = reactive({ name: '', role: '', model: '', backend: 'state', persona: '' })

// 按 kind 分类：custom=定制型 / composed=编排型（默认）
const customEmployees = computed(() =>
  employees.value.filter(e => (e.kind || 'composed') === 'custom'))
const composedEmployees = computed(() =>
  employees.value.filter(e => (e.kind || 'composed') === 'composed'))

function openNew() {
  Object.assign(form, { name: '', role: '', model: '', backend: 'state', persona: '' })
  showNew.value = true
}

async function reload() {
  loading.value = true
  try {
    const [empRes, defRes] = await Promise.all([
      api.get('/admin/employees'),
      api.get('/admin/defaults').catch(() => ({ data: {} })),
    ])
    employees.value = (empRes.data || []).filter(x => x && !x.error)
    if (!form.model && defRes.data?.model) form.model = defRes.data.model
  } catch (e) {
    message.error('加载员工列表失败：' + e.message)
  } finally {
    loading.value = false
  }
}

function goDetail(id) {
  router.push(`/app/admin/employee/${id}`)
}

function goQuickPrompts(id) {
  router.push(`/app/admin/employee/${id}/quick-prompts`)
}

function goCustomWorkspace(e) {
  const routeName = routeNameForEmployee(e.id)
  if (routeName !== 'chat') {
    router.push({ name: routeName })
  } else {
    // 未配置专属工作台路由的定制型员工，退回到详情页
    router.push(`/app/admin/employee/${e.id}`)
  }
}

async function createEmp() {
  if (!form.name.trim()) { message.warning('请填写名称'); return }
  creating.value = true
  try {
    const { data } = await api.post('/admin/employees', {
      name: form.name.trim(), role: form.role.trim(), model: form.model.trim(),
      backend: form.backend, persona: form.persona,
      kind: 'composed',  // 新建员工一律为编排型；定制型由代码模块化开发
    })
    if (data.error) { message.error('创建失败：' + data.error); return }
    message.success('已创建：' + data.id)
    showNew.value = false
    goDetail(data.id)
  } catch (e) {
    message.error('创建出错：' + e.message)
  } finally {
    creating.value = false
  }
}

onMounted(reload)
</script>

<style scoped>
.emp-list-page { height: 100%; overflow-y: auto; padding: 24px 28px 48px; font-family: var(--font-sans); }

/* ---------- 页头 ---------- */
.page-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; margin-bottom: 18px; }
.page-head-text { min-width: 0; }
.page-title { font-size: 20px; font-weight: 700; color: #0f172a; letter-spacing: -0.01em; }
.page-sub { margin-top: 6px; max-width: 720px; font-size: 13px; color: #64748b; line-height: 1.6; }
.page-head-actions { display: flex; gap: 8px; flex-shrink: 0; }

/* ---------- 空态 ---------- */
.page-empty {
  padding: 36px 0;
  text-align: center;
  color: #94a3b8;
  font-size: 13px;
  background: #fff;
  border: 1px dashed #e2e8f0;
  border-radius: 14px;
}

/* ---------- 分区 ---------- */
.emp-section { margin-bottom: 28px; }
.section-head { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
.section-head h2 { font-size: 15px; font-weight: 600; color: #0f172a; }
.section-count {
  padding: 1px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
}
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
  cursor: pointer;
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}
.emp-card:hover { transform: translateY(-2px); border-color: #cbd5e1; box-shadow: 0 12px 28px -10px rgba(15,23,42,0.16); }
.card-top { display: flex; align-items: center; gap: 10px; }
.emp-mark {
  width: 36px; height: 36px;
  border-radius: 10px;
  display: grid; place-items: center;
  font-size: 15px;
  font-weight: 700;
  flex-shrink: 0;
}
.custom-mark { background: #f5f3ff; color: #7c3aed; }
.composed-mark { background: #eff6ff; color: #2563eb; }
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
.card-meta { display: flex; align-items: center; gap: 6px 16px; min-width: 0; }
.card-model {
  font-family: var(--font-mono);
  font-size: 12px;
  color: #64748b;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-stats { display: flex; flex-wrap: wrap; gap: 6px 16px; font-size: 12px; color: #64748b; }
.card-acts {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid #f1f5f9;
}
.card-btns { display: flex; align-items: center; gap: 4px; flex-shrink: 0; }
.card-enter { font-size: 12px; color: #2563eb; opacity: 0; transition: opacity 0.15s; }
.custom-card .card-enter { color: #7c3aed; }
.emp-card:hover .card-enter { opacity: 1; }

.modal-footer { display: flex; justify-content: flex-end; gap: 10px; }
</style>
