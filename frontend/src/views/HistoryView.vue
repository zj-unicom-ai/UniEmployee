<!-- 会话历史：分页行式列表展示所有历史对话，支持按员工筛选和翻页 -->
<template>
  <div class="hist-page">
    <header class="hist-head">
      <div class="hist-head-text">
        <h1 class="hist-title">会话历史</h1>
        <p class="hist-sub">按员工、关键词与归档状态筛选历史对话，点击标题可回到对应会话；支持重命名、置顶、归档、查看执行过程与删除。</p>
      </div>
    </header>

    <div class="hist-toolbar">
      <n-select v-model:value="empFilter" :options="empOptions" placeholder="全部员工" clearable size="small" style="width:200px" @update:value="onFilterChange" />
      <n-input v-model:value="searchTerm" clearable size="small" class="search-input" placeholder="搜索标题或摘要" :input-props="{ 'aria-label': '搜索会话' }" @update:value="onSearchChange" />
      <n-select v-model:value="archiveFilter" :options="archiveOptions" size="small" style="width:120px" @update:value="onFilterChange" />
    </div>

    <section class="hist-section">
      <div class="section-head">
        <h2>会话列表</h2>
        <span class="section-count">{{ total }}</span>
      </div>
      <n-spin :show="loading">
        <div v-if="convList.length" class="row-list">
          <article v-for="row in convList" :key="row.conv_id" class="row-item">
            <span class="row-mark">{{ (empNames[row.employee_id] || row.employee_id || '?').slice(0, 1).toUpperCase() }}</span>
            <div class="row-main">
              <div class="row-title-line">
                <a
                  class="row-title"
                  @click="router.push({ name: routeNameForEmployee(row.employee_id), query: { conv: row.conv_id } })"
                >{{ row.pinned ? '置顶 · ' : '' }}{{ (row.title && row.title.trim()) ? row.title : (row.preview || '新对话') }}</a>
                <n-tag type="success" size="small" round :bordered="false">{{ empNames[row.employee_id] || row.employee_id }}</n-tag>
              </div>
              <div class="row-meta">
                <span>消息数 {{ row.message_count }}</span>
                <span>更新于 {{ fmtTime(row.updated_at) }}</span>
              </div>
            </div>
            <div class="row-actions">
              <n-button size="tiny" quaternary @click="beginRename(row)">重命名</n-button>
              <n-button v-if="!row.archived_at" size="tiny" quaternary @click="updateConv(row, { pinned: !row.pinned })">{{ row.pinned ? '取消置顶' : '置顶' }}</n-button>
              <n-button size="tiny" quaternary @click="updateConv(row, { archived: !row.archived_at })">{{ row.archived_at ? '移出归档' : '归档' }}</n-button>
              <n-button size="tiny" quaternary type="primary" @click="router.push({ name: 'trace', query: { conv: row.conv_id } })">执行过程</n-button>
              <n-button size="tiny" quaternary type="error" @click="confirmDelete(row)">删除</n-button>
            </div>
          </article>
        </div>
        <n-empty v-else description="没有符合条件的会话" class="empty-box" />
      </n-spin>
    </section>

    <PaginationBar
      :page="page"
      :page-size="pageSize"
      :total="total"
      @update:page="onPageChange"
    />
    <n-modal v-model:show="renameOpen" preset="card" title="重命名会话" style="width:min(420px, calc(100vw - 32px))">
      <n-input v-model:value="renameTitle" maxlength="60" show-count placeholder="输入会话名称" @keyup.enter="saveRename" />
      <template #footer>
        <div class="modal-actions">
          <n-button @click="renameOpen = false">取消</n-button>
          <n-button type="primary" :disabled="!renameTitle.trim()" @click="saveRename">保存</n-button>
        </div>
      </template>
    </n-modal>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { useDialog, useMessage } from 'naive-ui'
import api from '../api.js'
import PaginationBar from '../components/PaginationBar.vue'
import { routeNameForEmployee } from '../utils/employeeRoutes.js'

defineOptions({ name: 'HistoryView' })

const router = useRouter()
const dialog = useDialog()
const message = useMessage()

const employees = ref([])
const empNames = reactive({})
const convList = ref([])
const total = ref(0)
const loading = ref(true)
const empFilter = ref(null)
const page = ref(1)
const pageSize = ref(10)
const searchTerm = ref('')
const archiveFilter = ref('active')
const archiveOptions = [
  { label: '未归档', value: 'active' },
  { label: '已归档', value: 'archived' },
]
const renameOpen = ref(false)
const renameTitle = ref('')
const renameId = ref('')
let searchTimer = null
let requestSeq = 0

const empOptions = computed(() => employees.value.map(e => ({ label: e.name, value: e.id })))

function fmtTime(s) { return (s || '').replace('T', ' ').slice(5, 16) }

function confirmDelete(row) {
  dialog.warning({
    title: '删除会话',
    content: `确定删除会话「${(row.title || row.conv_id).slice(0, 40)}」？会话将从列表移除。`,
    positiveText: '删除',
    negativeText: '取消',
    onPositiveClick: () => deleteConv(row.conv_id),
  })
}

async function deleteConv(cid) {
  try {
    const { data } = await api.delete(`/conversations/${cid}`)
    if (data.error) { message.error(data.error); return }
    await loadConversations()
  } catch (e) { message.error(e.response?.data?.detail || '删除失败') }
}

function beginRename(row) {
  renameId.value = row.conv_id
  renameTitle.value = row.title || row.preview || ''
  renameOpen.value = true
}

async function saveRename() {
  const title = renameTitle.value.trim()
  if (!title || !renameId.value) return
  if (await updateConv({ conv_id: renameId.value }, { title })) renameOpen.value = false
}

async function updateConv(row, changes) {
  try {
    await api.patch(`/conversations/${row.conv_id}`, changes)
    await loadConversations()
    message.success('会话已更新')
    return true
  } catch (e) {
    message.error(e.response?.data?.detail || '会话操作失败')
    return false
  }
}

async function loadEmployees() {
  try {
    const { data } = await api.get('/employees')
    employees.value = data
    data.forEach(e => { empNames[e.id] = e.name })
  } catch {}
}

async function loadConversations() {
  const seq = ++requestSeq
  loading.value = true
  try {
    const params = { page: page.value, page_size: pageSize.value,
      q: searchTerm.value.trim(), archived: archiveFilter.value === 'archived' }
    if (empFilter.value) params.employee_id = empFilter.value
    const { data } = await api.get('/conversations', { params })
    if (seq !== requestSeq) return
    if (!data.items?.length && page.value > 1) {
      page.value--
      await loadConversations()
      return
    }
    convList.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    if (seq === requestSeq) message.error(e.response?.data?.detail || '会话加载失败')
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function onFilterChange() {
  clearTimeout(searchTimer)
  page.value = 1
  loadConversations()
}

function onSearchChange(value) {
  searchTerm.value = value || ''
  clearTimeout(searchTimer)
  requestSeq++
  searchTimer = setTimeout(() => {
    page.value = 1
    loadConversations()
  }, 300)
}

function onPageChange(p) {
  page.value = p
  loadConversations()
}

function onPageSizeChange(size) {
  pageSize.value = size
  page.value = 1
  loadConversations()
}

onMounted(async () => {
  await loadEmployees()
  await loadConversations()
})
onBeforeUnmount(() => {
  clearTimeout(searchTimer)
  requestSeq++
})
</script>

<style scoped>
.hist-page { height: 100%; overflow-y: auto; padding: 24px 28px 48px; font-family: var(--font-sans); }

/* ---------- 页头 ---------- */
.hist-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; margin-bottom: 18px; }
.hist-head-text { min-width: 0; }
.hist-title { font-size: 20px; font-weight: 700; color: #0f172a; letter-spacing: -0.01em; }
.hist-sub { margin-top: 6px; max-width: 720px; font-size: 13px; color: #64748b; line-height: 1.6; }

/* ---------- 工具栏 ---------- */
.hist-toolbar { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; }
.search-input { width: min(320px, 100%); }

/* ---------- 分区 ---------- */
.hist-section { margin-bottom: 20px; }
.section-head { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
.section-head h2 { font-size: 15px; font-weight: 600; color: #0f172a; }
.section-count { padding: 1px 8px; border-radius: 999px; background: #f1f5f9; color: #64748b; font-size: 11px; font-weight: 600; }

/* ---------- 行式列表 ---------- */
.row-list { background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; overflow: hidden; box-shadow: 0 1px 2px rgba(15,23,42,0.04); }
.row-item { display: flex; align-items: center; gap: 14px; padding: 14px 18px; border-bottom: 1px solid #f1f5f9; transition: background 0.15s ease; }
.row-item:last-child { border-bottom: 0; }
.row-item:hover { background: #f8fafc; }
.row-mark {
  width: 40px; height: 40px;
  border-radius: 11px;
  display: grid; place-items: center;
  background: linear-gradient(135deg, #3b82f6, #06b6d4);
  color: #fff;
  font-size: 15px;
  font-weight: 700;
  flex-shrink: 0;
}
.row-main { flex: 1; min-width: 0; }
.row-title-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.row-title { color: #0f172a; font-size: 14px; font-weight: 600; cursor: pointer; text-decoration: none; }
.row-title:hover { color: #2563eb; }
.row-meta { display: flex; flex-wrap: wrap; gap: 6px 16px; margin-top: 6px; color: #64748b; font-size: 12px; }
.row-actions { display: flex; align-items: center; gap: 4px; flex-shrink: 0; flex-wrap: wrap; justify-content: flex-end; }

/* ---------- 空态 ---------- */
.empty-box { padding: 36px 0; background: #fff; border: 1px dashed #e2e8f0; border-radius: 14px; }

.modal-actions { display: flex; justify-content: flex-end; gap: 8px; }
</style>
