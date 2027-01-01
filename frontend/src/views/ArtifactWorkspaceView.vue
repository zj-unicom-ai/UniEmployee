<!-- 数字员工产物工作区：汇总个人产物并支持本部门显式共享。 -->
<template>
  <main class="artifact-page">
    <header class="artifact-heading">
      <div class="heading-copy">
        <div class="heading-kicker">工作成果 · 文件归档</div>
        <h1>产物工作区</h1>
        <p>集中找回数字员工生成的报告、看板和文档；账号加入部门后，可共享单个产物，原对话仍保持私有。</p>
      </div>
      <div class="heading-index" aria-hidden="true">
        <span>当前视图</span>
        <strong>{{ total.toLocaleString() }}</strong>
        <small>项产物</small>
      </div>
    </header>

    <section class="artifact-controls" aria-label="搜索和筛选产物">
      <n-input
        v-model:value="query"
        clearable
        class="artifact-search"
        placeholder="搜索文件名、员工或会话标题"
        :input-props="{ 'aria-label': '搜索产物' }"
        @update:value="onSearchChange"
      >
        <template #prefix><span class="search-glyph" aria-hidden="true">⌕</span></template>
      </n-input>
      <n-select
        :value="scope"
        :options="scopeOptions"
        class="scope-select"
        aria-label="产物范围"
        @update:value="onScopeChange"
      />
      <n-button
        secondary
        aria-label="显示或隐藏 Python 执行脚本"
        :aria-pressed="showScripts"
        @click="toggleScriptsVisibility"
      >
        {{ showScripts ? '隐藏执行脚本' : '显示执行脚本' }}
      </n-button>
      <n-button secondary :loading="loading" aria-label="刷新产物" @click="loadArtifacts">
        <template #icon><span aria-hidden="true">↻</span></template>
        刷新
      </n-button>
    </section>

    <section class="artifact-results" aria-live="polite">
      <div class="results-label">
        <span class="results-title">{{ currentScopeLabel }}</span>
        <span class="result-count">{{ total }} 项</span>
      </div>

      <n-spin :show="loading">
        <div v-if="items.length" class="artifact-list">
          <article v-for="item in items" :key="item.artifact_id" class="artifact-row">
            <div class="file-type-mark" :class="`type-${fileKind(item.name)}`" aria-hidden="true">
              {{ fileIcon(item.name) }}
            </div>

            <div class="artifact-details">
              <div class="artifact-title-line">
                <h2 :title="item.name">{{ item.name }}</h2>
                <n-tag v-if="item.shared_with_department" size="small" type="success" :bordered="false">
                  本部门共享
                </n-tag>
                <n-tag v-else size="small" :bordered="false">未共享</n-tag>
              </div>
              <div class="artifact-subline">
                <template v-if="item.is_owner">
                  <span>{{ item.employee_id || '数字员工' }}</span>
                  <span class="subline-dot">·</span>
                  <span class="conversation-title" :title="item.conversation_title || '新对话'">
                    {{ item.conversation_title || '新对话' }}
                  </span>
                </template>
                <span v-else>同部门成员共享给你</span>
                <span class="subline-dot">·</span>
                <span>{{ fmtTime(item.created_at) }}</span>
                <span class="subline-dot">·</span>
                <span>{{ fmtSize(item.size) }}</span>
              </div>
            </div>

            <div class="artifact-actions">
              <n-button size="small" type="primary" secondary @click="preview(item)">查看</n-button>
              <n-button
                v-if="item.is_owner && (item.can_share || item.shared_with_department)"
                size="small"
                quaternary
                :loading="sharingId === item.artifact_id"
                @click="toggleDepartmentShare(item)"
              >
                {{ item.shared_with_department ? '撤销共享' : '共享到本部门' }}
              </n-button>
              <n-button
                v-if="item.is_owner && item.conv_id"
                size="small"
                quaternary
                :loading="openingConvId === item.artifact_id"
                @click="openConversation(item)"
              >
                打开对话
              </n-button>
            </div>
          </article>
        </div>

        <div v-else-if="!loading" class="artifact-empty">
          <div class="empty-mark" aria-hidden="true">▤</div>
          <h2>{{ query ? '没有匹配的产物' : emptyTitle }}</h2>
          <p>{{ query ? '试试缩短关键词，或切换产物范围。' : emptyDescription }}</p>
          <n-button v-if="scope === 'shared' && !query" quaternary @click="onScopeChange('all')">
            查看全部可见产物
          </n-button>
          <n-button v-else-if="!query" type="primary" secondary @click="router.push({ name: 'chat' })">
            前往对话工作台
          </n-button>
        </div>
      </n-spin>

      <PaginationBar
        v-if="total > pageSize"
        :page="page"
        :page-size="pageSize"
        :total="total"
        @update:page="onPageChange"
      />
    </section>

    <n-modal
      v-model:show="previewOpen"
      preset="card"
      :title="previewFile?.name || '查看产物'"
      class="artifact-preview-modal"
      :style="{ width: 'min(1120px, calc(100vw - 32px))' }"
    >
      <FileCard v-if="previewFile" :file="previewFile" />
    </n-modal>
  </main>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import api from '../api.js'
import PaginationBar from '../components/PaginationBar.vue'
import FileCard from '../components/chat/FileCard.vue'
import { routeNameForEmployee } from '../utils/employeeRoutes.js'

defineOptions({ name: 'ArtifactWorkspaceView' })

const router = useRouter()
const message = useMessage()
const items = ref([])
const total = ref(0)
const page = ref(1)
const pageSize = 15
const scope = ref('all')
const query = ref('')
const showScripts = ref(false)
const loading = ref(false)
const sharingId = ref(null)
const openingConvId = ref(null)
const previewOpen = ref(false)
const previewFile = ref(null)
const scopeOptions = [
  { label: '全部可见', value: 'all' },
  { label: '我创建的', value: 'mine' },
  { label: '部门共享给我', value: 'shared' },
]
const currentScopeLabel = computed(() => scopeOptions.find(x => x.value === scope.value)?.label || '全部可见')
const emptyTitle = computed(() => scope.value === 'shared' ? '暂时没有部门共享产物' : '这里还没有产物')
const emptyDescription = computed(() => scope.value === 'shared'
  ? '同事共享到你所在部门的文件会显示在这里。'
  : '在对话中让数字员工生成报告、看板或文档，它们会自动归档到这里。')

let searchTimer = null
let requestSeq = 0

async function loadArtifacts() {
  const seq = ++requestSeq
  loading.value = true
  try {
    const { data } = await api.get('/workspace/artifacts', {
      params: {
        q: query.value,
        scope: scope.value,
        page: page.value,
        page_size: pageSize,
        show_scripts: showScripts.value,
      },
    })
    if (seq !== requestSeq) return
    items.value = data.items || []
    total.value = data.total || 0
  } catch (error) {
    if (seq === requestSeq) message.error(error.response?.data?.detail || '产物列表加载失败')
  } finally {
    if (seq === requestSeq) loading.value = false
  }
}

function onSearchChange() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    page.value = 1
    loadArtifacts()
  }, 250)
}

function onScopeChange(value) {
  scope.value = value
  page.value = 1
  loadArtifacts()
}

function toggleScriptsVisibility() {
  showScripts.value = !showScripts.value
  page.value = 1
  loadArtifacts()
}

function onPageChange(value) {
  page.value = value
  loadArtifacts()
}

function preview(item) {
  previewFile.value = { ...item, name: item.name, path: item.path }
  previewOpen.value = true
}

async function toggleDepartmentShare(item) {
  const shared = !item.shared_with_department
  sharingId.value = item.artifact_id
  try {
    await api.put(`/workspace/artifacts/${item.artifact_id}/department-share`, { shared })
    message.success(shared ? '已共享到本部门' : '已撤销部门共享')
    await loadArtifacts()
  } catch (error) {
    message.error(error.response?.data?.detail || '共享设置失败')
  } finally {
    sharingId.value = null
  }
}

async function openConversation(item) {
  if (!item.conv_id || !item.employee_id) {
    message.warning('该产物没有可打开的关联对话')
    return
  }
  openingConvId.value = item.artifact_id
  const target = { name: routeNameForEmployee(item.employee_id), query: { conv: item.conv_id } }
  try {
    const targetPath = router.resolve(target).fullPath
    await router.push(target)
    if (router.currentRoute.value.fullPath !== targetPath) {
      message.error('对话页面未成功打开，请刷新后重试')
    }
  } catch (error) {
    message.error(error?.message || '打开对话失败，请稍后重试')
  } finally {
    openingConvId.value = null
  }
}

function extension(name) { return (name || '').split('.').pop().toLowerCase() }
function fileKind(name) {
  const ext = extension(name)
  if (['html', 'htm'].includes(ext)) return 'dashboard'
  if (['csv', 'xlsx', 'xls'].includes(ext)) return 'sheet'
  if (['doc', 'docx', 'pdf', 'ppt', 'pptx'].includes(ext)) return 'document'
  return 'text'
}
function fileIcon(name) {
  return ({ dashboard: '▥', sheet: '▦', document: '▤', text: '≡' })[fileKind(name)]
}
function fmtSize(size) {
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  if (size >= 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${size || 0} B`
}
function fmtTime(value) {
  if (!value) return '时间未知'
  return value.replace('T', ' ').slice(5, 16)
}

onMounted(loadArtifacts)
onBeforeUnmount(() => clearTimeout(searchTimer))
</script>

<style scoped>
.artifact-page {
  min-height: 100%;
  padding: 24px 28px 48px;
  color: #0f172a;
  font-family: var(--font-sans);
}

/* ---------- 页头 ---------- */
.artifact-heading {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20px;
  margin-bottom: 18px;
}
.heading-copy { min-width: 0; }
.heading-kicker {
  margin-bottom: 6px;
  color: #94a3b8;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
}
.heading-copy h1 {
  margin: 0;
  color: #0f172a;
  font-size: 20px;
  font-weight: 700;
  letter-spacing: -0.01em;
}
.heading-copy p {
  max-width: 720px;
  margin: 6px 0 0;
  color: #64748b;
  font-size: 13px;
  line-height: 1.6;
}
.heading-index {
  display: flex;
  flex: 0 0 auto;
  align-items: baseline;
  gap: 8px;
  padding: 14px 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  color: #64748b;
  font-size: 12px;
  white-space: nowrap;
}
.heading-index strong {
  color: #0f172a;
  font-family: var(--font-mono);
  font-size: 20px;
  font-weight: 700;
  line-height: 1.15;
}
.heading-index small { color: #94a3b8; font-size: 12px; }

/* ---------- 工具栏 ---------- */
.artifact-controls {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 16px;
  flex-wrap: wrap;
}
.artifact-search { flex: 1; min-width: 240px; max-width: 560px; }
.search-glyph { color: #94a3b8; font-size: 16px; line-height: 1; }
.scope-select { width: 170px; }

/* ---------- 结果 ---------- */
.artifact-results { min-height: 340px; }
.results-label {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}
.results-title {
  position: relative;
  padding-left: 12px;
  color: #0f172a;
  font-size: 15px;
  font-weight: 600;
}
.results-title::before {
  content: '';
  position: absolute;
  left: 0; top: 50%;
  transform: translateY(-50%);
  width: 3px; height: 16px;
  border-radius: 2px;
  background: linear-gradient(180deg, #3b82f6, #06b6d4);
}
.result-count {
  padding: 1px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #64748b;
  font-family: var(--font-mono);
  font-size: 11px;
  font-weight: 600;
}

/* ---------- 列表面板 ---------- */
.artifact-list {
  overflow: hidden;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.artifact-row {
  display: flex;
  align-items: center;
  gap: 14px;
  padding: 14px 18px;
  border-bottom: 1px solid #f1f5f9;
  transition: background-color 0.15s ease;
}
.artifact-row:last-child { border-bottom: 0; }
.artifact-row:hover { background: #f8fafc; }
.file-type-mark {
  display: grid;
  flex: 0 0 36px;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: #ecfeff;
  color: #0891b2;
  font-size: 17px;
}
.type-dashboard { background: #eff6ff; color: #2563eb; }
.type-sheet { background: #ecfdf5; color: #059669; }
.type-document { background: #fffbeb; color: #d97706; }
.type-text { background: #ecfeff; color: #0891b2; }
.artifact-details { flex: 1; min-width: 0; }
.artifact-title-line { display: flex; align-items: center; gap: 8px; min-width: 0; }
.artifact-title-line h2 {
  overflow: hidden;
  margin: 0;
  color: #0f172a;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.artifact-subline {
  display: flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
  margin-top: 6px;
  color: #64748b;
  font-size: 12px;
}
.conversation-title { overflow: hidden; max-width: 340px; text-overflow: ellipsis; white-space: nowrap; }
.subline-dot { color: #cbd5e1; }
.artifact-actions { display: flex; flex: 0 0 auto; align-items: center; gap: 8px; }

/* ---------- 空态 ---------- */
.artifact-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  padding: 36px 28px;
  background: #fff;
  border: 1px dashed #e2e8f0;
  border-radius: 14px;
  color: #94a3b8;
  text-align: center;
}
.empty-mark {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  background: #f1f5f9;
  color: #94a3b8;
  font-size: 17px;
}
.artifact-empty h2 { margin: 12px 0 4px; color: #0f172a; font-size: 15px; font-weight: 600; }
.artifact-empty p { margin: 0 0 14px; color: #94a3b8; font-size: 13px; line-height: 1.6; }

.artifact-preview-modal :deep(.n-card__content) { max-height: calc(88vh - 100px); overflow: auto; }

@media (max-width: 760px) {
  .artifact-page { padding: 16px 14px 32px; }
  .artifact-heading { flex-direction: column; gap: 12px; }
  .heading-index { display: none; }
  .artifact-search { flex-basis: 100%; max-width: none; }
  .scope-select { flex: 1; width: auto; }
  .artifact-row { align-items: flex-start; gap: 11px; padding: 13px 14px; }
  .artifact-title-line { flex-wrap: wrap; }
  .artifact-title-line h2 { max-width: 100%; }
  .artifact-subline { flex-wrap: wrap; row-gap: 3px; }
  .artifact-actions { flex-direction: column; align-items: flex-end; gap: 4px; }
  .conversation-title { max-width: 22ch; }
}
@media (prefers-reduced-motion: reduce) {
  .artifact-row { transition: none; }
}
</style>
