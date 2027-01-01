<!-- 案例列表页：展示所有数字员工列表，点击进入详情（独立页面，无需登录） -->
<template>
  <div class="cases-page">
    <!-- 导航（与 LandingView 一致） -->
    <nav class="nav" :class="{ scrolled: navScrolled }">
      <div class="nav-inner">
        <a href="/" class="nav-logo">UniEmployee</a>
        <div class="nav-links">
          <a href="/#capabilities">能力</a>
          <a href="/#how">工作方式</a>
          <a href="/#matrix">岗位</a>
          <a class="active">案例</a>
        </div>
      </div>
    </nav>

    <div class="cases-content">
      <h1 class="page-title">数字员工案例</h1>
      <p class="page-desc">了解各岗位数字员工的能力与应用场景</p>

      <div class="case-grid">
        <div v-for="emp in employees" :key="emp.id" class="case-card card-hover" @click="goDetail(emp.id)">
          <div class="case-avatar" :style="{ background: empGradient(emp.id) }">{{ (emp.name || emp.id).charAt(0) }}</div>
          <div class="case-info">
            <div class="case-name">{{ emp.name }}</div>
            <div class="case-role">{{ emp.role }}</div>
            <div class="case-tags">
              <span class="case-tag" v-for="sk in (emp.skills || []).slice(0, 3)" :key="sk">{{ sk }}</span>
            </div>
          </div>
          <div class="case-arrow">→</div>
        </div>
        <div v-if="!employees.length && !loading" class="empty-hint">暂无案例数据</div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import api from '../api.js'

defineOptions({ name: 'CasesView' })
const router = useRouter()
const navScrolled = ref(false)
const employees = ref([])
const loading = ref(true)

const gradients = [
  'linear-gradient(135deg,#3b82f6,#06b6d4)',
  'linear-gradient(135deg,#8b5cf6,#ec4899)',
  'linear-gradient(135deg,#10b981,#06b6d4)',
  'linear-gradient(135deg,#f59e0b,#ef4444)',
]
function empGradient(id) { return gradients[(id?.charCodeAt(0) || 0) % gradients.length] }

function goDetail(id) { router.push({ name: 'case-detail', params: { id } }) }

function onScroll() { navScrolled.value = window.scrollY > 40 }

onMounted(async () => {
  window.addEventListener('scroll', onScroll, { passive: true })
  try {
    const { data } = await api.get('/public/employees')
    employees.value = data || []
  } catch {} finally { loading.value = false }
})

onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
})
</script>

<style scoped>
/* 页面外壳：全宽浅色，顶部留出固定导航高度 */
.cases-page { min-height: 100vh; padding-top: 64px; background: #f1f5f9; color: #0f172a; font-family: var(--font-sans); }
.nav {
  position: fixed; top: 0; left: 0; right: 0; z-index: 100; height: 64px;
  display: flex; align-items: center;
  background: transparent; transition: all 0.3s;
}
.nav.scrolled { background: rgba(255,255,255,.85); backdrop-filter: blur(20px) saturate(180%); border-bottom: 1px solid #e2e8f0; }
.nav-inner { width: 100%; padding: 0 28px; display: flex; align-items: center; justify-content: space-between; }
.nav-logo {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.01em;
  background: linear-gradient(135deg, #2563eb, #0891b2);
  -webkit-background-clip: text;
  -webkit-text-fill-color: transparent;
  background-clip: text;
  text-decoration: none;
}
.nav-links { display: flex; gap: 32px; }
.nav-links a { font-size: 14px; color: #64748b; text-decoration: none; cursor: pointer; }
.nav-links a:hover, .nav-links a.active { color: #0f172a; }
.cases-content { padding: 24px 28px 48px; }
.page-title { font-size: 20px; font-weight: 700; color: #0f172a; letter-spacing: -0.01em; }
.page-desc { margin-top: 6px; max-width: 720px; margin-bottom: 20px; font-size: 13px; color: #64748b; line-height: 1.6; }
.case-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px; }
.case-card {
  display: flex; align-items: center; gap: 12px;
  padding: 16px; background: #fff; border: 1px solid #e2e8f0;
  border-radius: 14px; box-shadow: 0 1px 2px rgba(15,23,42,.04);
  cursor: pointer; transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}
.case-card:hover { transform: translateY(-2px); border-color: #cbd5e1; box-shadow: 0 12px 28px -10px rgba(15,23,42,.16); }
.case-avatar { width: 36px; height: 36px; border-radius: 10px; display: grid; place-items: center; font-size: 15px; font-weight: 700; color: #fff; flex-shrink: 0; }
.case-info { flex: 1; min-width: 0; }
.case-name { font-size: 14px; font-weight: 600; color: #0f172a; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.case-role { font-size: 13px; color: #64748b; margin-top: 2px; }
.case-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
.case-tag { font-size: 11px; background: #f8fafc; color: #64748b; padding: 2px 8px; border-radius: 999px; border: 1px solid #e2e8f0; }
.case-arrow { font-size: 16px; color: #94a3b8; flex-shrink: 0; }
.empty-hint { grid-column: 1 / -1; padding: 36px; text-align: center; color: #94a3b8; font-size: 13px; background: #fff; border: 1px dashed #e2e8f0; border-radius: 14px; }
</style>
