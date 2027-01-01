<template>
  <main class="raw-docs-page">
    <header class="page-head">
      <button class="back" type="button" @click="router.push({ name: 'market-intel-sources' })">← 数据源配置</button>
      <div class="head-row">
        <div>
          <span class="eyebrow">SOURCE EVIDENCE</span>
          <h1>待核验资料</h1>
          <p>这里展示已抓取的原始资料和核验状态；“已初筛”表示已整理内容范围与候选领域，仍未核验的资料不会计入有效研究依据。</p>
        </div>
        <div class="head-actions">
          <button class="secondary" type="button" :disabled="loading || triaging" @click="loadDocuments">刷新列表</button>
          <button class="primary" type="button" :disabled="loading || triaging || !(summary.unverified > 0)" @click="runLocalTriage">
            {{ triaging ? '本地初筛中…' : '本地初筛未核验资料' }}
          </button>
        </div>
      </div>
      <div class="summary-grid">
        <div><b>{{ summary.raw_documents || 0 }}</b><span>原始资料</span></div>
        <div><b>{{ summary.unverified || 0 }}</b><span>未核验</span></div>
        <div><b>{{ summary.needs_review || 0 }}</b><span>待复核</span></div>
        <div><b>{{ summary.triaged || 0 }}</b><span>已初筛</span></div>
        <div><b>{{ summary.source_attributed || 0 }}</b><span>已关联观察</span></div>
      </div>
    </header>

    <div v-if="error" class="notice error" role="alert">{{ error }}</div>
    <div v-if="success" class="notice success" role="status">{{ success }}</div>

    <section class="panel">
      <form class="filters" @submit.prevent="applyFilters">
        <label>核验状态
          <select v-model="status" @change="applyFilters">
            <option value="unverified">未核验</option>
            <option value="needs_review">待复核</option>
            <option value="triaged">已初筛</option>
            <option value="source_attributed">已关联观察</option>
            <option value="all">全部资料</option>
          </select>
        </label>
        <label>数据源
          <select v-model="sourceId" @change="applyFilters">
            <option value="">全部数据源</option>
            <option v-for="source in sources" :key="source.id" :value="source.id">{{ source.name }}</option>
          </select>
        </label>
        <label class="search-field">搜索标题或正文
          <input v-model.trim="search" type="search" maxlength="100" placeholder="输入关键词后回车">
        </label>
        <button class="primary" type="submit">搜索</button>
      </form>

      <div class="list-heading">
        <div><h2>{{ statusLabel }}资料</h2><span>共 {{ total }} 篇去重后的文档</span></div>
        <span v-if="topicId" class="topic-chip">{{ topicName(topicId) }}</span>
      </div>

      <div v-if="loading" class="empty">正在读取原始资料…</div>
      <div v-else-if="!items.length" class="empty">当前条件下没有资料。可切换状态或清除筛选后查看。</div>
      <div v-else class="document-list">
        <article v-for="item in items" :key="item.document_id" class="document-card">
          <div class="document-topline">
            <div class="badges">
              <span class="quality-badge" :class="`quality-${item.quality_status}`">{{ qualityLabel(item.quality_status) }}</span>
              <span class="content-badge">{{ contentLabel(item.content_source) }}</span>
              <span v-if="item.source_count > 1" class="duplicate-badge">{{ item.source_count }} 个来源</span>
            </div>
            <time>{{ formatDate(item.published_at || item.publication_month || item.fetched_at) }}</time>
          </div>
          <h3><a :href="item.canonical_url" target="_blank" rel="noopener noreferrer">{{ item.title || item.document_title || '（无标题）' }}</a></h3>
          <div class="source-list">
            <span v-for="source in item.sources" :key="`${source.source_id}:${source.url}`" class="source-chip">
              {{ source.source_name }} · {{ discoveryLabel(source.discovery_status) }}
            </span>
          </div>
          <p v-if="item.quality_reason" class="quality-reason">核验说明：{{ item.quality_reason }}</p>
          <div v-if="item.triage?.triage_method === 'local_rules'" class="triage-box">
            <div class="triage-heading"><strong>本地预审</strong><span>{{ item.triage.evidence_scope_label }} · {{ item.triage.body_chars }} 字</span></div>
            <div class="triage-topics">
              <span v-for="topic in item.triage.candidate_topics || []" :key="topic" class="topic-chip">{{ topicName(topic) }}</span>
              <span v-for="category in item.triage.suggested_categories || []" :key="`${category.topic_id}:${category.category_id}`" class="category-chip">{{ category.name }}</span>
            </div>
            <p>{{ item.triage.relevance_hint }}；匹配词：{{ (item.triage.matched_keywords || []).join('、') || '无' }}</p>
            <p><b>下一步：</b>{{ item.triage.next_action }}</p>
            <small v-if="item.quality_status === 'source_attributed'">这条资料现已关联研究观察；关键词提示仅供分类参考。</small>
            <small v-else>本地关键词初筛，仍需核查来源原文；未调用平台大模型，不计入有效研究依据。</small>
          </div>
          <p v-if="item.excerpt" class="excerpt">{{ item.excerpt }}</p>
          <div class="document-foot"><span>抓取 {{ formatDate(item.fetched_at) }}</span><span>最近发现 {{ formatDate(item.last_seen_at) }}</span><span v-if="item.observation_id">观察记录 {{ item.observation_id }}</span></div>
        </article>
      </div>

      <footer v-if="total > pageSize" class="pagination">
        <button class="secondary" type="button" :disabled="loading || page === 0" @click="changePage(-1)">上一页</button>
        <span>第 {{ page + 1 }} / {{ pageCount }} 页</span>
        <button class="secondary" type="button" :disabled="loading || page + 1 >= pageCount" @click="changePage(1)">下一页</button>
      </footer>
    </section>
  </main>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../../../api.js'

const route = useRoute()
const router = useRouter()
const items = ref([])
const sources = ref([])
const summary = ref({})
const total = ref(0)
const loading = ref(false)
const triaging = ref(false)
const error = ref('')
const success = ref('')
const status = ref('triaged')
const sourceId = ref('')
const search = ref('')
const page = ref(0)
const pageSize = 30
const topicId = computed(() => typeof route.query.topic === 'string' ? route.query.topic : '')
const pageCount = computed(() => Math.max(1, Math.ceil(total.value / pageSize)))
const statusLabel = computed(() => ({ unverified: '未核验', needs_review: '待复核', triaged: '已初筛', source_attributed: '已关联观察', all: '全部' })[status.value] || '原始')

function topicName(id) { return ({ 'ai-frontier': 'AI 前沿观察', 'embodied-intelligence': '具身智能', 'policy-analysis': '政策分析' })[id] || id }
function qualityLabel(value) { return ({ unverified: '未核验', needs_review: '待复核', triaged: '已初筛', source_attributed: '已关联观察' })[value] || value || '未核验' }
function contentLabel(value) { return ({ article_fetch: '原文已抓取', fulltext: 'Feed 含正文', summary: '仅有摘要', rss: 'Feed 元数据' })[value] || value || '未知内容类型' }
function discoveryLabel(value) { return ({ discovered: '已发现', fetched: '正文可读', fetch_failed: '正文抓取失败', queued: '处理中', observation_saved: '观察已保存' })[value] || value || '状态未知' }
function formatDate(value) {
  if (!value) return '时间未知'
  const date = new Date(value.length === 7 ? `${value}-01T00:00:00` : value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString('zh-CN', { year: 'numeric', month: '2-digit', day: '2-digit' })
}

async function loadSources() {
  try {
    const { data } = await api.get('/market-research/sources')
    sources.value = data.items || []
  } catch (err) {
    error.value = err.response?.data?.detail || '数据源列表暂时无法加载。'
  }
}

async function loadDocuments() {
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get('/market-research/source-documents', { params: {
      status: status.value, source_id: sourceId.value, topic_id: topicId.value,
      q: search.value, limit: pageSize, offset: page.value * pageSize,
    } })
    items.value = data.items || []
    total.value = Number(data.total || 0)
    summary.value = data.summary || {}
  } catch (err) {
    error.value = err.response?.data?.detail || '原始资料暂时无法加载。'
  } finally {
    loading.value = false
  }
}

async function runLocalTriage() {
  triaging.value = true
  error.value = ''
  success.value = ''
  try {
    const { data } = await api.post('/market-research/source-documents/local-triage')
    success.value = `已初筛 ${Number(data.processed || 0)} 篇；只整理正文范围与候选领域，未调用平台大模型，也未计入有效研究依据。`
    status.value = 'triaged'
    page.value = 0
    await loadDocuments()
  } catch (err) {
    error.value = err.response?.data?.detail || '本地初筛失败，请稍后重试。'
  } finally {
    triaging.value = false
  }
}

function applyFilters() { page.value = 0; loadDocuments() }
function changePage(direction) { page.value = Math.max(0, page.value + direction); loadDocuments() }

onMounted(async () => {
  await Promise.all([loadSources(), loadDocuments()])
})
</script>

<style scoped>
.raw-docs-page { padding: 24px 28px 48px; color: #0f172a; font-family: var(--font-sans); font-size: 13px; line-height: 1.6; }

/* ---------- 页头 ---------- */
.page-head { margin-bottom: 18px; }
.back { padding: 0; border: 0; color: #64748b; background: none; cursor: pointer; font: 500 13px var(--font-sans); }
.back:hover { color: #2563eb; }
.head-row,.list-heading { display: flex; align-items: center; justify-content: space-between; gap: 18px; }
.head-row { align-items: flex-start; margin-top: 12px; }
.head-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.eyebrow { color: #94a3b8; font: 600 11px var(--font-mono); letter-spacing: .08em; }
h1 { margin: 6px 0 0; color: #0f172a; font-size: 20px; font-weight: 700; letter-spacing: -0.01em; }
.head-row p { max-width: 720px; margin: 6px 0 0; color: #64748b; font-size: 13px; line-height: 1.6; }
.summary-grid { display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin-top: 16px; }
.summary-grid div { display: flex; align-items: baseline; gap: 9px; padding: 14px 16px; border: 1px solid #e2e8f0; border-radius: 12px; background: #fff; box-shadow: 0 1px 2px rgba(15,23,42,.04); }
.summary-grid b { color: #0f172a; font: 700 20px var(--font-sans); }
.summary-grid span { color: #64748b; font-size: 12px; }

/* ---------- 面板 ---------- */
.panel { margin-top: 16px; padding: 16px; border: 1px solid #e2e8f0; border-radius: 14px; background: #fff; box-shadow: 0 1px 2px rgba(15,23,42,.04); transition: transform .18s ease, box-shadow .18s ease, border-color .18s ease; }
.panel:hover { transform: translateY(-2px); border-color: #cbd5e1; box-shadow: 0 12px 28px -10px rgba(15,23,42,.16); }
.filters { display: grid; grid-template-columns: 150px 220px minmax(200px, 1fr) auto; align-items: end; gap: 12px; }
.filters label { display: flex; flex-direction: column; gap: 6px; color: #64748b; font-size: 12px; }
.filters select,.filters input { min-width: 0; height: 38px; padding: 0 10px; border: 1px solid #e2e8f0; border-radius: 8px; color: #334155; background: #fff; font: 13px var(--font-sans); }
.primary,.secondary { min-height: 36px; padding: 8px 13px; border: 1px solid #e2e8f0; border-radius: 8px; color: #334155; background: #fff; cursor: pointer; font: 600 13px var(--font-sans); transition: .16s ease; }
.primary { border-color: #2563eb; color: #fff; background: #2563eb; }
.primary:hover:not(:disabled) { background: #1d4ed8; }
.secondary:hover:not(:disabled) { border-color: #cbd5e1; background: #f8fafc; }
button:disabled { opacity: .55; cursor: not-allowed; }
.list-heading { margin: 24px 0 12px; padding-top: 16px; border-top: 1px solid #f1f5f9; }
.list-heading h2 { display: inline; margin: 0 10px 0 0; color: #0f172a; font-size: 15px; font-weight: 600; }
.list-heading span { color: #94a3b8; font-size: 12px; }
.topic-chip,.source-chip { display: inline-flex; padding: 4px 8px; border-radius: 999px; color: #2563eb; background: #eff6ff; font-size: 11px; font-weight: 600; }

/* ---------- 资料列表 ---------- */
.document-list { border-top: 1px solid #f1f5f9; }
.document-card { padding: 16px 8px 15px; border-bottom: 1px solid #f1f5f9; transition: background .15s ease; }
.document-card:hover { background: #f8fafc; }
.document-topline,.badges,.source-list,.document-foot { display: flex; align-items: center; flex-wrap: wrap; gap: 8px; }
.document-topline { justify-content: space-between; }
.document-topline time,.document-foot { color: #94a3b8; font-size: 12px; }
.quality-badge,.content-badge,.duplicate-badge { display: inline-flex; padding: 4px 8px; border-radius: 999px; color: #d97706; background: #fffbeb; font-size: 11px; font-weight: 600; }
.quality-source_attributed { color: #059669; background: #ecfdf5; }
.quality-needs_review { color: #d97706; background: #fffbeb; }
.quality-triaged { color: #2563eb; background: #eff6ff; }
.content-badge { color: #64748b; background: #f1f5f9; }
.duplicate-badge { color: #7c3aed; background: #f5f3ff; }
.document-card h3 { margin: 10px 0 8px; font-size: 14px; font-weight: 600; line-height: 1.6; }
.document-card h3 a { color: #0f172a; text-decoration: none; }
.document-card h3 a:hover { color: #2563eb; text-decoration: underline; }
.source-list { margin: 0 0 7px; }
.quality-reason { margin: 7px 0; color: #b91c1c; font-size: 12px; line-height: 1.6; }
.triage-box { margin: 9px 0 11px; padding: 12px; border: 1px solid #e2e8f0; border-radius: 10px; background: #f8fafc; }
.triage-heading,.triage-topics { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; }
.triage-heading { justify-content: space-between; color: #334155; font-size: 12px; }
.triage-heading span,.triage-box small { color: #94a3b8; font-size: 12px; }
.triage-topics { margin-top: 8px; }
.category-chip { display: inline-flex; padding: 4px 8px; border-radius: 999px; color: #7c3aed; background: #f5f3ff; font-size: 11px; font-weight: 600; }
.triage-box p { margin: 7px 0 0; color: #64748b; font-size: 12px; line-height: 1.6; }
.triage-box small { display: block; margin-top: 7px; }
.excerpt { display: -webkit-box; overflow: hidden; margin: 8px 0 11px; color: #64748b; font-size: 13px; line-height: 1.6; -webkit-box-orient: vertical; -webkit-line-clamp: 3; }
.document-foot { gap: 15px; }

/* ---------- 空态、分页与提示 ---------- */
.empty { padding: 28px; border: 1px dashed #e2e8f0; border-radius: 14px; color: #94a3b8; font-size: 13px; text-align: center; }
.pagination { display: flex; align-items: center; justify-content: center; gap: 16px; margin-top: 18px; }
.pagination span { color: #64748b; font-size: 12px; }
.notice.error { margin-top: 16px; padding: 12px; border: 1px solid #fecaca; border-radius: 10px; color: #b91c1c; background: #fef2f2; font-size: 13px; }
.notice.success { margin-top: 16px; padding: 12px; border: 1px solid #a7f3d0; border-radius: 10px; color: #059669; background: #ecfdf5; font-size: 13px; }
@media(max-width:760px) {
  .raw-docs-page { padding: 16px 14px 32px; }
  .head-row { align-items: flex-start; flex-direction: column; }
  .summary-grid { grid-template-columns: repeat(2, 1fr); }
  .filters { grid-template-columns: 1fr 1fr; }
  .filters .search-field { grid-column: 1 / -1; }
}
</style>
