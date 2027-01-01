<template>
  <div class="detail-page">
    <!-- 导航（与 LandingView 一致） -->
    <nav class="nav" :class="{ scrolled: navScrolled }">
      <div class="nav-inner">
        <a href="/" class="nav-logo">UniEmployee</a>
        <div class="nav-links">
          <a href="/#capabilities">能力</a>
          <a href="/#how">工作方式</a>
          <a href="/#matrix">岗位</a>
          <a href="/cases">案例</a>
          <a class="active">详情</a>
        </div>
      </div>
    </nav>

    <div class="detail-content">
      <div class="detail-back" @click="router.push({name:'cases'})">← 返回案例列表</div>
      <div v-if="!emp" class="empty-hint">员工不存在</div>
      <div v-else>
        <div class="detail-header">
          <div class="detail-avatar" :style="{ background: empGradient(emp.id) }">{{ (emp.name || emp.id).charAt(0) }}</div>
          <div>
            <div class="detail-name">{{ emp.name }}</div>
            <div class="detail-role">{{ emp.role }}</div>
          </div>
        </div>
        <div class="detail-section">
          <h3>技能配置</h3>
          <div class="detail-tags">
            <span class="detail-tag" v-for="sk in (emp.skills || [])" :key="sk">{{ sk }}</span>
            <span v-if="!emp.skills?.length" class="text-muted">暂未配置</span>
          </div>
        </div>
        <div class="detail-section">
          <h3>工具列表</h3>
          <div class="detail-tags">
            <span class="detail-tag tool-tag" v-for="t in (emp.tools || [])" :key="t">{{ t }}</span>
            <span v-if="!emp.tools?.length" class="text-muted">暂未配置</span>
          </div>
        </div>
        <div class="detail-section">
          <h3>说明</h3>
          <p class="text-muted">详细的能力介绍和典型案例正在完善中，敬请期待</p>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import api from '../api.js'

defineOptions({ name: 'CaseDetailView' })
const router = useRouter()
const route = useRoute()
const navScrolled = ref(false)
const emp = ref(null)

const gradients = [
  'linear-gradient(135deg,#3b82f6,#06b6d4)',
  'linear-gradient(135deg,#8b5cf6,#ec4899)',
  'linear-gradient(135deg,#10b981,#06b6d4)',
  'linear-gradient(135deg,#f59e0b,#ef4444)',
]
function empGradient(id) { return gradients[(id?.charCodeAt(0) || 0) % gradients.length] }

function onScroll() { navScrolled.value = window.scrollY > 40 }

onMounted(async () => {
  window.addEventListener('scroll', onScroll, { passive: true })
  try {
    const { data } = await api.get(`/public/employees/${route.params.id}`)
    emp.value = data.error ? null : data
  } catch { emp.value = null }
})

onUnmounted(() => {
  window.removeEventListener('scroll', onScroll)
})
</script>

<style scoped>
/* 页面外壳：全宽浅色，顶部留出固定导航高度 */
.detail-page { min-height: 100vh; padding-top: 64px; background: #f1f5f9; color: #0f172a; font-family: var(--font-sans); }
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
.detail-content { padding: 24px 28px 48px; }
.detail-back { font-size: 13px; color: #2563eb; cursor: pointer; margin-bottom: 16px; display: inline-block; }
.detail-back:hover { text-decoration: underline; }
.detail-header {
  display: flex; align-items: center; gap: 12px; margin-bottom: 16px;
  padding: 16px; background: #fff; border: 1px solid #e2e8f0; border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15,23,42,.04);
}
.detail-avatar { width: 36px; height: 36px; border-radius: 10px; display: grid; place-items: center; font-size: 15px; font-weight: 700; color: #fff; flex-shrink: 0; }
.detail-name { font-size: 14px; font-weight: 600; color: #0f172a; }
.detail-role { font-size: 13px; color: #64748b; margin-top: 2px; }
.detail-section {
  margin-bottom: 14px; padding: 16px;
  background: #fff; border: 1px solid #e2e8f0; border-radius: 14px;
  box-shadow: 0 1px 2px rgba(15,23,42,.04);
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}
.detail-section:hover { transform: translateY(-2px); border-color: #cbd5e1; box-shadow: 0 12px 28px -10px rgba(15,23,42,.16); }
.detail-section h3 { font-size: 15px; font-weight: 600; color: #0f172a; margin-bottom: 12px; }
.detail-tags { display: flex; flex-wrap: wrap; gap: 8px; }
.detail-tag { font-size: 12px; background: #eff6ff; color: #2563eb; padding: 3px 10px; border-radius: 999px; }
.tool-tag { background: #ecfdf5; color: #059669; }
.text-muted { font-size: 13px; color: #94a3b8; line-height: 1.6; }
.empty-hint { padding: 36px; text-align: center; color: #94a3b8; font-size: 13px; background: #fff; border: 1px dashed #e2e8f0; border-radius: 14px; }
</style>
