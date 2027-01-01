<!-- 管理后台布局：左侧导航侧栏 + 顶部栏 + 内容区（含 keep-alive 缓存） -->
<template>
  <n-layout has-sider class="main-layout" :class="{ 'chat-workspace': route.name === 'chat', 'nav-collapsed': collapsed }"
            @keydown.esc="closeMobileNavigation">
    <button v-if="isChatMobile && !collapsed" class="mobile-navigation-backdrop" type="button"
            aria-label="关闭导航" @click="collapsed = true"></button>
    <!-- 侧边栏 -->
    <n-layout-sider
      bordered
      :width="240"
      :collapsed-width="64"
      collapse-mode="width"
      v-model:collapsed="collapsed"
      :inert="isChatMobile && collapsed"
      :aria-hidden="isChatMobile && collapsed ? true : undefined"
    >
      <div class="logo-area" @click="router.push({ name: 'home' })">
        <div class="logo-mark">U</div>
        <transition name="fade">
          <div v-if="!collapsed" class="logo-text">
            <span class="brand">UniEmployee</span>
            <span class="brand-sub">数字员工平台</span>
          </div>
        </transition>
      </div>

      <div class="nav-section">
        <n-menu
          :collapsed="collapsed"
          :collapsed-width="64"
          :collapsed-icon-size="22"
          :options="menuOptions"
          :value="activeKey"
          v-model:expanded-keys="expandedKeys"
          @update:value="onMenuSelect"
        />
      </div>

      <div class="nav-section bottom-section">
        <n-menu
          :collapsed="collapsed"
          :collapsed-width="64"
          :collapsed-icon-size="22"
          :options="bottomNavOptions"
          :value="activeKey"
          @update:value="onMenuSelect"
        />
      </div>
    </n-layout-sider>

    <!-- 主区域 -->
    <n-layout>
      <!-- 顶栏 -->
      <n-layout-header bordered class="app-header">
        <div class="header-left">
          <n-button text @click="collapsed = !collapsed" class="collapse-btn"
                    :aria-label="collapsed ? '展开导航' : '收起导航'" :aria-expanded="!collapsed">
            <svg width="20" height="20" viewBox="0 0 20 20" fill="none"><path d="M4 5h12M4 10h8M4 15h12" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"/></svg>
          </n-button>
          <span class="page-title">{{ currentPageTitle }}</span>
        </div>
        <div class="header-right">
          <n-tag v-if="auth.isAdmin" type="info" size="small" round :bordered="false" class="role-tag">管理员</n-tag>
          <n-dropdown :options="userMenuOptions" @select="onUserMenuSelect">
            <n-button quaternary size="small" class="user-btn">
              <div class="user-avatar">{{ auth.username.charAt(0).toUpperCase() }}</div>
              <span class="user-name">{{ auth.username }}</span>
              <svg width="12" height="12" viewBox="0 0 12 12" fill="none" style="margin-left:4px;opacity:0.5"><path d="M3 5l3 3 3-3" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </n-button>
          </n-dropdown>
        </div>
      </n-layout-header>

      <!-- 内容 -->
      <n-layout-content class="app-content">
        <router-view v-slot="{ Component }">
          <transition name="content-fade" mode="out-in">
            <component :is="Component" :key="route.name" />
          </transition>
        </router-view>
      </n-layout-content>
    </n-layout>
  </n-layout>
</template>

<script setup>
import { ref, computed, h, onMounted, onBeforeUnmount } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { NIcon } from 'naive-ui'
import { useAuthStore } from '../stores/auth.js'

const router = useRouter()
const route = useRoute()
const auth = useAuthStore()
const collapsed = ref(false)
const narrowScreen = ref(false)
const isChatMobile = computed(() => route.name === 'chat' && narrowScreen.value)

function closeMobileNavigation() {
  if (isChatMobile.value) collapsed.value = true
}

function collapseNavOnNarrowScreen() {
  narrowScreen.value = window.innerWidth <= 768
  if (narrowScreen.value) collapsed.value = true
}

onMounted(() => {
  collapseNavOnNarrowScreen()
  window.addEventListener('resize', collapseNavOnNarrowScreen)
})
onBeforeUnmount(() => window.removeEventListener('resize', collapseNavOnNarrowScreen))

// 系统设置受控展开：切到非系统设置栏目时自动收起父项，
// 避免父项一直占空间。包含父项 key 和所有子项 key。
const SETTINGS_GROUP_KEYS = [
  'settings', 'guard-words', 'guard-tools',
  'im', 'model-manager', 'audit-logs', 'users', 'ontology', 'automation', 'evaluation',
]
// 默认收起；切到系统设置子项时由 onMenuSelect 展开
const expandedKeys = ref([])

function iconEl(svg) {
  return () => h(NIcon, null, {
    default: () => h('svg', { width: '18', height: '18', viewBox: '0 0 24 24', fill: 'none', innerHTML: svg })
  })
}

const mainNavOptions = [
  { label: '平台首页', key: 'home', icon: iconEl('<path d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>') },
  { label: '对话工作台', key: 'chat', icon: iconEl('<path d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>') },
  { label: '产物工作区', key: 'artifacts', icon: iconEl('<path d="M7 3h7l5 5v13H7a2 2 0 01-2-2V5a2 2 0 012-2z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M14 3v5h5M9 13h6M9 17h6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>') },
  { label: '会话历史', key: 'history', icon: iconEl('<path d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>') },
  { label: '资源中心', key: 'resources', icon: iconEl('<path d="M19 11H5m14 0a2 2 0 012 2v6a2 2 0 01-2 2H5a2 2 0 01-2-2v-6a2 2 0 012-2m14 0V9a2 2 0 00-2-2M5 11V9a2 2 0 012-2m0 0V5a2 2 0 012-2h6a2 2 0 012 2v2M7 7h10" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>') },
  { label: '连接器', key: 'my-connectors', icon: iconEl('<path d="M10 13a5 5 0 007.54.54l3-3a5 5 0 00-7.07-7.07l-1.72 1.71M14 11a5 5 0 00-7.54-.54l-3 3a5 5 0 007.07 7.07l1.72-1.71" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>') },
  { label: 'MCP 网关', key: 'mcp-gateway', icon: iconEl('<path d="M12 3v3m0 12v3M5.6 5.6l2.1 2.1m8.6 8.6l2.1 2.1M3 12h3m12 0h3M5.6 18.4l2.1-2.1m8.6-8.6l2.1-2.1" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><circle cx="12" cy="12" r="3.2" stroke="currentColor" stroke-width="1.5"/>') },
]

const adminOnlyNavOptions = [
  { label: '员工管理', key: 'admin', icon: iconEl('<path d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>') },
]

const bottomNavOptions = [
  { label: '返回首页', key: 'landing', icon: iconEl('<path d="M3 12l2-2m0 0l7-7 7 7M5 10v10a1 1 0 001 1h3m10-11l2 2m-2-2v10a1 1 0 01-1 1h-3m-6 0a1 1 0 001-1v-4a1 1 0 011-1h2a1 1 0 011 1v4a1 1 0 001 1m-6 0h6" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>') },
]

// 系统设置（admin）：固定在侧边栏最下方的设置入口
const settingsNavOptions = [
  {
    label: '系统设置', key: 'settings',
    icon: iconEl('<path d="M10.325 4.317c.426-1.756 2.924-1.756 3.35 0a1.724 1.724 0 002.573 1.066c1.543-.94 3.31.826 2.37 2.37a1.724 1.724 0 001.065 2.572c1.756.426 1.756 2.924 0 3.35a1.724 1.724 0 00-1.066 2.573c.94 1.543-.826 3.31-2.37 2.37a1.724 1.724 0 00-2.572 1.065c-.426 1.756-2.924 1.756-3.35 0a1.724 1.724 0 00-2.573-1.066c-1.543.94-3.31-.826-2.37-2.37a1.724 1.724 0 00-1.065-2.572c-1.756-.426-1.756-2.924 0-3.35a1.724 1.724 0 001.066-2.573c-.94-1.543.826-3.31 2.37-2.37.996.608 2.296.07 2.572-1.065z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M15 12a3 3 0 11-6 0 3 3 0 016 0z" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'),
    children: [
      { label: '安全护栏', key: 'guard-words' },
      { label: 'IM 频道', key: 'im' },
      { label: '模型管理', key: 'model-manager' },
      { label: '用户管理', key: 'users' },
      { label: '业务本体', key: 'ontology' },
      { label: '自动任务', key: 'automation' },
      { label: '运行评估', key: 'evaluation' },
      { label: '审计日志', key: 'audit-logs' },
    ],
  },
]

const pageTitleMap = {
  home: '平台首页', chat: '对话工作台', artifacts: '产物工作区', history: '会话历史',
  trace: '执行过程', resources: '资源中心', 'my-connectors': '连接器', 'mcp-gateway': 'MCP 网关',
  'employee-publication': '发布与集成',
  'gateway-approvals': '待办审批',
  admin: '员工管理', users: '系统设置 · 用户管理', 'change-password': '修改密码',

  automation: '系统设置 · 自动任务',
  evaluation: '系统设置 · 运行评估', profile: '个人档案',
  settings: '系统设置',
  'guard-words': '系统设置 · 安全护栏', 'guard-tools': '系统设置 · 安全护栏',
  'model-manager': '系统设置 · 模型管理',
  'audit-logs': '系统设置 · 审计日志',
  analyst: '数据分析 · 对话问数',
  'market-intel': '小察 · 行业研究工作台',
  'analyst-datasources': '数据分析 · 库表配置',
  'analyst-terminologies': '数据分析 · 术语配置',
  'analyst-sql-examples': '数据分析 · SQL 示例',
}
const currentPageTitle = computed(() => pageTitleMap[route.name] || 'UniEmployee')

const activeKey = computed(() => {
  const n = route.name
  if (n === 'change-password' || n === 'profile') return undefined
  if (n === 'market-intel') return undefined
  if (n === 'employee-publication') return 'admin'
  // 安全护栏两个 tab 都高亮侧边栏「系统设置 → 安全护栏」子项
  if (n === 'guard-words' || n === 'guard-tools') return 'guard-words'
  return n
})

const menuOptions = computed(() => {
  // 显式顺序：平台首页 → 对话工作台 → 产物工作区 → [员工管理] → 资源中心 → 我的连接器
  //         → [业务本体/自动任务/用户管理/运行评估] → 会话历史 → [系统设置]
  // 方括号项仅 admin 可见
  const items = []
  items.push(mainNavOptions.find(x => x.key === 'home'))
  items.push(mainNavOptions.find(x => x.key === 'chat'))
  items.push(mainNavOptions.find(x => x.key === 'artifacts'))
  if (auth.isAdmin) {
    items.push(adminOnlyNavOptions.find(x => x.key === 'admin'))
  }
  items.push(mainNavOptions.find(x => x.key === 'resources'))
  items.push(mainNavOptions.find(x => x.key === 'my-connectors'))
  if (auth.isAdmin) {
    items.push(mainNavOptions.find(x => x.key === 'mcp-gateway'))
    items.push(...adminOnlyNavOptions.filter(x => x.key !== 'admin'))
  }
  items.push(mainNavOptions.find(x => x.key === 'history')) // 会话历史放系统设置前
  if (auth.isAdmin) {
    items.push(...settingsNavOptions)
  }
  return items
})

function onMenuSelect(key) {
  if (isChatMobile.value) collapsed.value = true
  if (key === 'landing') {
    router.push({ name: 'landing' })
    return
  }
  // 切到系统设置子项时展开父项；切到其他栏目时收起，避免占空间
  if (SETTINGS_GROUP_KEYS.includes(key) && key !== 'settings') {
    expandedKeys.value = ['settings']
  } else if (key !== 'settings') {
    expandedKeys.value = []
  }
  if (key !== 'change-password') {
    router.push({ name: key })
  } else {
    router.push({ name: 'change-password' })
  }
}

const userMenuOptions = [
  { label: '个人档案', key: 'profile' },
  { label: '待办审批', key: 'gateway-approvals' },
  { label: '修改密码', key: 'change-password' },
  { type: 'divider', key: 'd1' },
  { label: '退出登录', key: 'logout' },
]

function onUserMenuSelect(key) {
  if (key === 'logout') {
    auth.logout()
    router.push({ name: 'login' })
  } else if (key === 'change-password') {
    router.push({ name: 'change-password' })
  } else if (key === 'profile') {
    router.push({ name: 'profile' })
  } else if (key === 'gateway-approvals') {
    router.push({ name: 'gateway-approvals' })
  }
}
</script>

<style scoped>
.main-layout {
  height: 100vh;
}
.mobile-navigation-backdrop {
  position: fixed; inset: 0; z-index: 50;
  border: 0; background: rgba(15, 23, 42, .36); cursor: default;
}

/* 侧边栏 */
.logo-area {
  height: 64px;
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 0 20px;
  cursor: pointer;
  border-bottom: 1px solid rgba(255,255,255,0.06);
}
.logo-mark {
  width: 34px;
  height: 34px;
  border-radius: 10px;
  background: linear-gradient(135deg, #3b82f6, #06b6d4);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 17px;
  font-weight: 700;
  color: #fff;
  flex-shrink: 0;
  box-shadow: 0 0 20px rgba(59,130,246,0.25);
}
.logo-text { overflow: hidden; }
.brand {
  font-size: 15px;
  font-weight: 700;
  color: #fff;
  white-space: nowrap;
}
.brand-sub {
  font-size: 11px;
  color: #64748b;
  white-space: nowrap;
}

/* 侧边栏纵向三段：logo 固定 / 主导航可滚动 / 底部入口固定，
   菜单展开变长时只滚动中间一段，不再压到「返回首页」下面 */
.main-layout :deep(.n-layout-sider) {
  display: flex;
  flex-direction: column;
}
.logo-area { flex-shrink: 0; }
.nav-section { padding: 8px; }
.nav-section:not(.bottom-section) {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}
.nav-section-title {
  font-size: 10px;
  font-weight: 600;
  color: #475569;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 8px 12px 4px;
}
.bottom-section {
  flex-shrink: 0;
  border-top: 1px solid rgba(255,255,255,0.06);
}

/* 顶栏 */
.app-header {
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
  background: rgba(255,255,255,0.95) !important;
  backdrop-filter: blur(8px);
}
.header-left {
  display: flex;
  align-items: center;
  gap: 14px;
}
.collapse-btn { color: #64748b; }
.page-title {
  font-size: 16px;
  font-weight: 600;
  color: #0f172a;
}
.header-right {
  display: flex;
  align-items: center;
  gap: 12px;
}

/* 用户按钮 */
.user-btn {
  display: flex !important;
  align-items: center;
  gap: 8px;
  padding: 4px 12px 4px 4px !important;
  border-radius: 20px !important;
  transition: background var(--transition-fast);
}
.user-btn:hover { background: #f1f5f9 !important; }
.user-avatar {
  width: 28px;
  height: 28px;
  border-radius: 50%;
  background: linear-gradient(135deg, #3b82f6, #2563eb);
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.user-name {
  font-size: 13px;
  font-weight: 500;
  color: #334155;
}
.role-tag { font-weight: 500; }

@media (max-width: 640px) {
  .app-header { padding: 0 12px; }
  .header-left { gap: 8px; }
  .user-name { display: none; }
}

@media (max-width: 768px) {
  .chat-workspace :deep(.n-layout-sider) {
    position: fixed; inset: 0 auto 0 0; z-index: 60;
    height: 100dvh; box-shadow: 8px 0 28px rgba(15, 23, 42, .16);
  }
  .chat-workspace.nav-collapsed :deep(.n-layout-sider) { visibility: hidden; }
}

/* 内容区 */
.app-content {
  height: calc(100vh - 56px);
  background: #f1f5f9;
  overflow-y: auto;
}

/* 内容区局部切换动画，避免管理后台整个布局闪烁 */
.content-fade-enter-active {
  transition: opacity 0.15s ease;
}
.content-fade-leave-active {
  transition: opacity 0.1s ease;
}
.content-fade-enter-from,
.content-fade-leave-to {
  opacity: 0;
}
</style>
