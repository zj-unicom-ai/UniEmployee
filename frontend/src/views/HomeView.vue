<!-- 平台首页：欢迎横幅、统计磁贴、快捷入口、数字员工列表 -->
<template>
  <div class="home-page">
    <!-- 顶部欢迎横幅：渐变主色 + 装饰光斑 -->
    <div class="hero-section">
      <div class="hero-deco hero-deco-1"></div>
      <div class="hero-deco hero-deco-2"></div>
      <div class="hero-content">
        <div class="hero-badge">
          <span class="hero-badge-dot"></span>
          UniEmployee · 数字员工平台
        </div>
        <h1 class="hero-title">
          欢迎回来，<span class="hero-name">{{ auth.username }}</span>
        </h1>
        <p class="hero-sub">让 AI 成为你的数字劳动力 — 配置人设、技能、工具与知识库，开启企业级数字员工协作</p>
        <div class="hero-actions">
          <n-button type="primary" @click="router.push({name:'chat'})" class="start-btn">
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="margin-right:6px"><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z"/></svg>
            开始对话
          </n-button>
        </div>
      </div>
    </div>

    <!-- 统计磁贴：图标块 + 数字 + 标签 -->
    <div class="stats-grid">
      <div v-for="s in basicStats" :key="s.label" class="stat-tile">
        <span class="tile-icon" :style="{ background: s.color }">{{ s.icon }}</span>
        <span class="tile-body">
          <span class="tile-value">{{ s.value }}</span>
          <span class="tile-label">{{ s.label }}</span>
        </span>
      </div>
    </div>

    <!-- Token 统计栏 -->
    <div class="token-bar" v-if="tokenStats.length">
      <div v-for="s in tokenStats" :key="s.label" class="stat-tile">
        <span class="tile-icon token-icon">{{ s.icon }}</span>
        <span class="tile-body">
          <span class="tile-value">{{ s.value }}</span>
          <span class="tile-label">{{ s.label }}</span>
        </span>
      </div>
    </div>

    <!-- 快捷入口 -->
    <div class="section">
      <div class="section-header">
        <div class="section-head">
          <h2 class="section-title">快捷入口</h2>
        </div>
      </div>
      <div class="quick-grid">
        <div class="quick-card" @click="router.push({name:'chat'})">
          <div class="quick-icon" style="background:#eff6ff">💬</div>
          <div class="quick-info">
            <div class="quick-label">对话工作台</div>
            <div class="quick-desc">与你的数字员工交流</div>
          </div>
        </div>
        <div class="quick-card" @click="router.push({name:'history'})">
          <div class="quick-icon" style="background:#f5f3ff">🕘</div>
          <div class="quick-info">
            <div class="quick-label">会话历史</div>
            <div class="quick-desc">查看过往对话记录</div>
          </div>
        </div>
        <div v-if="auth.isAdmin" class="quick-card" @click="router.push({name:'admin'})">
          <div class="quick-icon" style="background:#ecfdf5">👥</div>
          <div class="quick-info">
            <div class="quick-label">员工管理</div>
            <div class="quick-desc">配置数字员工</div>
          </div>
        </div>
        <div class="quick-card" @click="router.push({name:'resources'})">
          <div class="quick-icon" style="background:#fffbeb">📚</div>
          <div class="quick-info">
            <div class="quick-label">资源中心</div>
            <div class="quick-desc">管理技能与知识库</div>
          </div>
        </div>
      </div>
    </div>

    <!-- 数字员工 -->
    <div class="section">
      <div class="section-header">
        <div class="section-head">
          <h2 class="section-title">数字员工</h2>
          <span class="section-count">{{ employees.length }}</span>
        </div>
        <n-button text type="primary" @click="router.push({name:'chat'})" class="section-more">查看全部 →</n-button>
      </div>
      <div class="emp-grid">
        <div
          v-for="emp in employees"
          :key="emp.id"
          class="emp-card"
          @click="startChat(emp)"
        >
          <div class="card-top">
            <div class="emp-mark" :style="{ background: empGradient(emp.id) }">
              {{ emp.name?.charAt(0) || '?' }}
            </div>
            <div class="card-title">
              <div class="card-name">{{ emp.name }}</div>
              <code class="card-id">{{ emp.id }}</code>
            </div>
          </div>
          <p class="card-desc">{{ emp.role || '暂无描述' }}</p>
          <div class="card-acts">
            <span class="emp-status">
              <span class="status-dot"></span>
              在线
            </span>
            <span class="acts-spacer"></span>
            <n-button size="tiny" type="primary" @click.stop="startChat(emp)">开始对话</n-button>
          </div>
        </div>
        <div v-if="!employees.length && !loading" class="empty-hint">
          暂无已分配的数字员工
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth.js'
import { routeNameForEmployee } from '../utils/employeeRoutes.js'
import api from '../api.js'

defineOptions({ name: 'HomeView' })

const router = useRouter()
const auth = useAuthStore()
const employees = ref([])
const loading = ref(true)

const basicStats = reactive([
  { icon: '👥', label: '数字员工', value: '—', color: '#eff6ff' },
  { icon: '⚡', label: '技能', value: '—', color: '#ecfdf5' },
  { icon: '🔧', label: '工具', value: '—', color: '#f5f3ff' },
  { icon: '💬', label: '会话', value: '—', color: '#fffbeb' },
])

const tokenStats = reactive([
  { icon: '🔤', label: '累计 Token 消耗', value: '—' },
  { icon: '📊', label: '今日 Token 消耗', value: '—' },
])

const gradients = [
  'linear-gradient(135deg,#3b82f6,#06b6d4)',
  'linear-gradient(135deg,#8b5cf6,#ec4899)',
  'linear-gradient(135deg,#10b981,#06b6d4)',
  'linear-gradient(135deg,#f59e0b,#ef4444)',
]
function empGradient(id) {
  return gradients[(id?.charCodeAt(0) || 0) % gradients.length]
}

async function loadData() {
  try {
    const [catalogRes, empRes, convRes, tokenRes] = await Promise.all([
      api.get('/catalog'),
      api.get('/employees'),
      api.get('/conversations', { params: { limit: 0 } }),
      api.get('/traces/stats'),
    ])
    const cat = catalogRes.data
    const emps = empRes.data || []
    employees.value = Array.isArray(emps)
      ? emps.map(e => ({ id: e.id, ...e }))
      : []
    basicStats[0].value = employees.value.length
    basicStats[1].value = cat.skills?.length || 0
    basicStats[2].value = cat.tools?.length || 0
    const convData = convRes.data
    basicStats[3].value = Array.isArray(convData) ? convData.length : (convData?.total ?? 0)
    const tokens = tokenRes.data || {}
    tokenStats[0].value = tokens.total_tokens ? (tokens.total_tokens / 1000).toFixed(0) + 'k' : '—'
    tokenStats[1].value = tokens.today_tokens ? (tokens.today_tokens / 1000).toFixed(0) + 'k' : '—'
  } catch {} finally { loading.value = false }
}

// 定制型员工（如 xiaoshu）有专属工作台路由，编排型进统一聊天页
function startChat(emp) {
  router.push({ name: routeNameForEmployee(emp.id), query: { emp: emp.id } })
}

onMounted(loadData)
</script>

<style scoped>
.home-page {
  padding: 24px 28px 48px;
  color: #0f172a;
  font-family: var(--font-sans);
}

/* ---------- 欢迎横幅：渐变主背景 + 装饰光斑 ---------- */
.hero-section {
  position: relative;
  overflow: hidden;
  padding: 28px 32px;
  margin-bottom: 20px;
  border-radius: 14px;
  background: linear-gradient(135deg, #1e3a8a 0%, #3b82f6 45%, #06b6d4 100%);
  box-shadow: 0 12px 28px -10px rgba(15, 23, 42, 0.16);
}
.hero-deco {
  position: absolute;
  border-radius: 50%;
  filter: blur(48px);
  pointer-events: none;
}
.hero-deco-1 {
  width: 280px; height: 280px;
  top: -80px; right: -40px;
  background: rgba(255, 255, 255, 0.18);
}
.hero-deco-2 {
  width: 220px; height: 220px;
  bottom: -100px; left: 30%;
  background: rgba(6, 182, 212, 0.35);
}
.hero-content { position: relative; z-index: 1; }
.hero-badge {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 4px 12px;
  margin-bottom: 12px;
  border: 1px solid rgba(255, 255, 255, 0.25);
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.12);
  color: rgba(255, 255, 255, 0.92);
  font-size: 12px;
  font-weight: 500;
  backdrop-filter: blur(6px);
}
.hero-badge-dot {
  width: 6px; height: 6px;
  border-radius: 50%;
  background: #4ade80;
  box-shadow: 0 0 8px #4ade80;
  animation: pulse 2s ease-in-out infinite;
}
.hero-title {
  margin-bottom: 8px;
  color: #fff;
  font-size: 26px;
  font-weight: 700;
  line-height: 1.25;
  letter-spacing: -0.01em;
}
.hero-name {
  background: linear-gradient(135deg, #fef3c7, #fde68a);
  -webkit-background-clip: text;
  background-clip: text;
  -webkit-text-fill-color: transparent;
}
.hero-sub {
  max-width: 580px;
  margin-bottom: 18px;
  color: rgba(255, 255, 255, 0.85);
  font-size: 14px;
  line-height: 1.6;
}
.start-btn {
  height: 38px;
  padding: 0 20px !important;
  border: none !important;
  border-radius: 10px !important;
  background: rgba(255, 255, 255, 0.95) !important;
  color: #1e3a8a !important;
  font-size: 13px;
  font-weight: 600;
  box-shadow: 0 4px 14px rgba(0, 0, 0, 0.15);
}
.start-btn:hover {
  background: #fff !important;
  transform: translateY(-1px);
  box-shadow: 0 6px 20px rgba(0, 0, 0, 0.2);
}

/* ---------- 统计磁贴 / Token 统计栏 ---------- */
.stats-grid,
.token-bar {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 12px;
}
.stats-grid { margin-bottom: 12px; }
.token-bar { margin-bottom: 28px; }
.stat-tile {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 14px 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 12px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.tile-icon {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 40px;
  height: 40px;
  border-radius: 11px;
  font-size: 18px;
}
.token-icon { background: #ecfeff; }
.tile-body { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.tile-value { color: #0f172a; font-size: 20px; font-weight: 700; line-height: 1.15; }
.tile-label { color: #64748b; font-size: 12px; }

/* ---------- 分区 ---------- */
.section { margin-bottom: 28px; }
.section-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.section-head { display: flex; align-items: center; gap: 8px; min-width: 0; }
.section-title {
  position: relative;
  padding-left: 12px;
  color: #0f172a;
  font-size: 15px;
  font-weight: 600;
}
.section-title::before {
  content: '';
  position: absolute;
  left: 0; top: 50%;
  transform: translateY(-50%);
  width: 3px; height: 16px;
  border-radius: 2px;
  background: linear-gradient(180deg, #3b82f6, #06b6d4);
}
.section-count {
  padding: 1px 8px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #64748b;
  font-size: 11px;
  font-weight: 600;
}
.section-more { font-size: 13px; }

/* ---------- 快捷入口 ---------- */
.quick-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 14px;
}
.quick-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  cursor: pointer;
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}
.quick-card:hover {
  transform: translateY(-2px);
  border-color: #cbd5e1;
  box-shadow: 0 12px 28px -10px rgba(15, 23, 42, 0.16);
}
.quick-icon {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  font-size: 17px;
}
.quick-info { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
.quick-label {
  overflow: hidden;
  color: #0f172a;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.quick-desc {
  overflow: hidden;
  color: #64748b;
  font-size: 13px;
  line-height: 1.6;
  text-overflow: ellipsis;
  white-space: nowrap;
}

/* ---------- 数字员工卡片 ---------- */
.emp-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 14px;
}
.emp-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 16px;
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  cursor: pointer;
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}
.emp-card:hover {
  transform: translateY(-2px);
  border-color: #cbd5e1;
  box-shadow: 0 12px 28px -10px rgba(15, 23, 42, 0.16);
}
.card-top { display: flex; align-items: center; gap: 10px; }
.emp-mark {
  display: grid;
  place-items: center;
  flex-shrink: 0;
  width: 36px;
  height: 36px;
  border-radius: 10px;
  color: #fff;
  font-size: 15px;
  font-weight: 700;
}
.card-title { flex: 1; min-width: 0; }
.card-name {
  overflow: hidden;
  color: #0f172a;
  font-size: 14px;
  font-weight: 600;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-id {
  display: block;
  margin-top: 2px;
  overflow: hidden;
  color: #94a3b8;
  font-family: var(--font-mono);
  font-size: 11px;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.card-desc {
  flex: 1;
  margin: 0;
  overflow: hidden;
  color: #64748b;
  font-size: 13px;
  line-height: 1.6;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
}
.card-acts {
  display: flex;
  align-items: center;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid #f1f5f9;
}
.acts-spacer { flex: 1; }
.emp-status {
  display: flex;
  align-items: center;
  gap: 6px;
  color: #059669;
  font-size: 12px;
}
.status-dot {
  width: 6px; height: 6px;
  border-radius: 50%;
  background: #10b981;
  box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.5);
  animation: pulse-dot 2s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.5; }
}
@keyframes pulse-dot {
  0% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0.5); }
  70% { box-shadow: 0 0 0 6px rgba(16, 185, 129, 0); }
  100% { box-shadow: 0 0 0 0 rgba(16, 185, 129, 0); }
}

/* ---------- 空态 ---------- */
.empty-hint {
  grid-column: 1 / -1;
  padding: 32px;
  background: #fff;
  border: 1px dashed #e2e8f0;
  border-radius: 14px;
  color: #94a3b8;
  font-size: 13px;
  text-align: center;
}

@media (max-width: 720px) {
  .home-page { padding: 16px 14px 32px; }
  .hero-section { padding: 22px 20px; }
  .hero-title { font-size: 22px; }
}
</style>
