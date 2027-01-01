<!--
单条消息组件：用户消息 / bot 消息（含 trace、子代理、审批、评价）
emit: rated(msg, rating, reason)
-->
<template>
  <div>
    <!-- 用户消息 -->
    <div v-if="msg.role === 'user'" class="msg-wrapper user-wrapper">
      <div class="msg user">
        <div v-if="msg.skills?.length" class="user-skills">
          <span v-for="skill in msg.skills" :key="skill">技能：{{ skill }}</span>
        </div>
        <div v-if="msg.content" class="msg-text">{{ msg.content }}</div>
        <div v-if="msg.attachments && msg.attachments.length" class="user-atts">
          <span v-for="(a, ai) in msg.attachments" :key="ai" class="user-att" :title="a.path">
            {{ a.name }}<span v-if="a.size" class="user-att-size">（{{ fmtSize(a.size) }}）</span>
          </span>
        </div>
      </div>
      <div class="msg-meta">
        <span class="msg-time">{{ msg.time }}</span>
        <button type="button" class="msg-copy" aria-label="复制问题" title="复制问题" @click="copyText(msg.content)">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>
        </button>
      </div>
    </div>

    <!-- Bot 消息 -->
    <div v-else class="msg-wrapper bot-wrapper">
      <span class="assistant-mark"><EmployeeMark /></span>
      <div class="assistant-content">
      <div class="assistant-heading">{{ assistantName }}</div>
      <div class="msg bot" :class="{ 'has-desk-result': hasDeskResult }">
        <DeskTicketResult v-if="hasDeskResult" :result="msg.deskResult" :actions="ticketActions"
                          :busy="busy" @detail="$emit('ticket-detail', $event)" />
        <div v-else-if="msg.html" class="md" v-html="msg.html"></div>
        <div v-else-if="msg.content" class="md">{{ msg.content }}</div>
        <!-- 报告/看板 HTML（REPORT_HTML_START/END 抽取通道），iframe 沙箱渲染 + 下载/新窗口 -->
        <ReportViewer v-if="msg.reportHtml" :html="msg.reportHtml" style="margin: 8px 0 4px" />
        <div v-if="msg.error" class="msg-error">
          <span>⚠ {{ msg.error }}</span>
          <n-button v-if="msg._retryPayload" size="tiny" @click="$emit('retry', msg)">重试</n-button>
        </div>
        <div v-else-if="msg.status === 'stopped'" class="msg-status stopped-status">
          已停止生成。{{ msg.content || msg.html ? '以上为当前已收到的部分内容。' : '' }}
          <n-button v-if="msg._retryPayload" text size="tiny" @click="$emit('retry', msg)">重新发送</n-button>
        </div>
        <div v-if="msg.notice" class="msg-status running-status">{{ msg.notice }}</div>
        <div v-if="!hasDeskResult && !msg.html && !msg.content && !msg.error && msg.status !== 'stopped' && msg.status !== 'retried'" class="msg-loading">
          <span class="loading-dot">.</span>
          <span class="loading-dot">.</span>
          <span class="loading-dot">.</span>
        </div>
      </div>
      <div class="msg-meta">
        <span class="msg-time">{{ msg.time }}</span>
        <button type="button" class="msg-copy" aria-label="复制回答" title="复制回答" @click="copyText(msg._md || msg.content)">
          <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2" ry="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>
        </button>

        <!-- 评价按钮 -->
        <template v-if="msg.run_id && !msg._evaluated">
          <button type="button" class="eval-btn" aria-label="评价回答有用" @click="$emit('rate', msg, 1, idx)" title="有用">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 9V5a3 3 0 00-3-3l-4 9v11h11.28a2 2 0 002-1.7l1.38-9a2 2 0 00-2-2.3H14zM7 22H4a2 2 0 01-2-2v-7a2 2 0 012-2h3"/></svg>
          </button>
          <button type="button" class="eval-btn" aria-label="评价回答没用" @click="showReason = !showReason" title="没用">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 15v4a3 3 0 003 3l4-9V2H5.72a2 2 0 00-2 1.7l-1.38 9a2 2 0 002 2.3H10zM17 2h3a2 2 0 012 2v7a2 2 0 01-2 2h-3"/></svg>
          </button>
        </template>
        <span v-else-if="msg._evaluated === 1" class="eval-btn evaluated-up" title="已评价有用">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M14 9V5a3 3 0 00-3-3l-4 9v11h11.28a2 2 0 002-1.7l1.38-9a2 2 0 00-2-2.3H14zM7 22H4a2 2 0 01-2-2v-7a2 2 0 012-2h3"/></svg>
        </span>
        <span v-else-if="msg._evaluated === -1" class="eval-btn evaluated-down" title="已评价没用">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M10 15v4a3 3 0 003 3l4-9V2H5.72a2 2 0 00-2 1.7l-1.38 9a2 2 0 002 2.3H10zM17 2h3a2 2 0 012 2v7a2 2 0 01-2 2h-3"/></svg>
        </span>
      </div>

      <!-- 点踩原因 -->
      <ReasonPopover
        :show="showReason"
        :selected="reasonSelected"
        @select="reasonSelected = $event"
        @cancel="closeReason"
        @confirm="(val) => { $emit('rate', msg, -1, idx, val); closeReason() }"
      />

      <!-- Trace -->
      <n-collapse v-if="msg.trace && msg.trace.length" :default-expanded-names="msg.traceExpanded ? ['t'] : []" class="trace-collapse">
        <n-collapse-item name="t">
          <template #header>
            <span class="trace-badge">执行过程</span>
            <span class="trace-count">{{ msg.trace.length }} 项</span>
          </template>
          <div v-for="(t, ti) in msg.trace" :key="ti" class="trace-item" :class="t.type">
            <template v-if="t.type === 'think'">
              <div class="think-box">
                <span class="think-label">{{ t._preamble ? '过程说明' : '模型思考' }}</span>
                <span class="think-text">{{ t.content }}</span>
              </div>
            </template>
            <template v-else-if="t.type === 'tool'">
              <div class="tool-box" :class="{ 'tool-error': t.status === 'error' }">
                <b>{{ t.name }}</b>
                <span v-if="t.args">({{ t.args }})</span>
                <span v-if="t.status === 'start'"> 调用中…</span>
                <span v-else-if="t.status === 'error'" class="tool-status-err"> ✗ 失败</span>
                <span v-else> ✓</span>
                <pre v-if="t.preview">{{ t.preview }}</pre>
              </div>
            </template>
          </div>
        </n-collapse-item>
      </n-collapse>

      <!-- 子代理：运行中自动展开看进度，结束自动收起；手动展开/收起不被自动逻辑覆盖 -->
      <n-collapse v-if="msg.subagents && msg.subagents.length" class="trace-collapse subagent-collapse"
                  :expanded-names="saExpanded" @update:expanded-names="onSaExpand">
        <n-collapse-item v-for="sa in msg.subagents" :key="sa.name" :name="sa.name">
          <template #header>
            <span class="trace-badge subagent-badge">子代理</span>
            <span class="subagent-name">{{ sa.name }}</span>
            <span class="subagent-status" :class="sa.status">{{ subagentStatusText(sa.status) }}</span>
          </template>
          <div v-if="sa.output" class="md subagent-output" v-html="renderMd(sa.output)"></div>
          <div v-else-if="sa.status === 'started'" class="subagent-running">子代理检索与归纳进行中，完成后此处展示结论…</div>
        </n-collapse-item>
      </n-collapse>

      <div v-if="inlineReports.length" class="report-archive-note" role="status">
        <span class="archive-mark" aria-hidden="true">✓</span>
        <span>{{ inlineReports.length }} 份 HTML 看板已归档到产物工作区</span>
        <n-button size="tiny" text @click="openArtifactWorkspace">查看工作区 ↗</n-button>
      </div>

      <!-- 其他会话产物（文档、表格、脚本等） -->
      <div v-if="regularFiles.length" class="file-list">
        <FileCard v-for="f in regularFiles" :key="f.path" :file="f" />
      </div>

      <!-- 审批卡片 -->
      <div v-if="msg.approval" class="approval-card">
        <div class="approval-head">
          <b>⚠ 人工审批</b>　员工请求执行 <b>{{ msg.approval.tool }}</b>
          <span v-if="msg.approval.args">，参数：<code>{{ msg.approval.args }}</code></span>
        </div>
        <div v-if="!msg.approval.resolved" class="approval-btns">
          <n-button size="small" type="success" @click="$emit('approve', msg.approval.id, idx)">批准</n-button>
          <n-button size="small" type="error" @click="$emit('reject', msg.approval.id, idx)">拒绝</n-button>
        </div>
        <div v-else class="approval-resolved">{{ msg.approval.resolved }}</div>
      </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useMessage } from 'naive-ui'
import ReasonPopover from './ReasonPopover.vue'
import FileCard from './FileCard.vue'
import DeskTicketResult from './DeskTicketResult.vue'
import EmployeeMark from './EmployeeMark.vue'
import ReportViewer from '../agent/analyst/ReportViewer.vue'
import { renderMd } from '../../composables/useChatStream.js'

const props = defineProps({
  msg: { type: Object, required: true },
  idx: { type: Number, required: true },
  ticketActions: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
  assistantName: { type: String, default: '数字员工' },
})
defineEmits(['rate', 'approve', 'reject', 'retry', 'ticket-detail'])

const showReason = ref(false)
const reasonSelected = ref(null)
const feedback = useMessage()
const router = useRouter()
const hasDeskResult = computed(() => props.msg.deskResult?.kind === 'zhiying_ticket_list'
  && Array.isArray(props.msg.deskResult.items)
  && props.msg.deskResult.items.every(t => Number.isSafeInteger(t?.id) && t.id > 0
    && typeof t.title === 'string' && typeof t.status === 'string'))
const inlineReports = computed(() => (props.msg.files || []).filter(f => f.artifact_type === 'inline_report'))
const regularFiles = computed(() => (props.msg.files || []).filter(f => f.artifact_type !== 'inline_report'))

function openArtifactWorkspace() {
  router.push({ name: 'artifacts' })
}

function closeReason() {
  showReason.value = false
  reasonSelected.value = null
}

async function copyText(text) {
  if (!text) return
  try {
    await navigator.clipboard.writeText(text)
    feedback.success('已复制')
  } catch {
    feedback.error('复制失败，请检查浏览器剪贴板权限')
  }
}

function fmtSize(n) {
  if (!n) return ''
  if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + 'MB'
  if (n >= 1024) return Math.round(n / 1024) + 'KB'
  return n + 'B'
}

function subagentStatusText(status) {
  const map = { started: '运行中', completed: '已完成', failed: '失败', interrupted: '已中断' }
  return map[status] || status
}

// 运行中自动展开、结束自动收起；saAuto 记录自动展开过的项，
// 用户手动展开的已完成项不会被自动收起
const saExpanded = ref([])
const saAuto = ref([])
watch(() => (props.msg.subagents || []).map(s => `${s.name}:${s.status}`).join('|'), () => {
  for (const sa of props.msg.subagents || []) {
    if (sa.status === 'started') {
      if (!saExpanded.value.includes(sa.name)) {
        saExpanded.value = [...saExpanded.value, sa.name]
        saAuto.value = [...saAuto.value, sa.name]
      }
    } else if (saAuto.value.includes(sa.name)) {
      saExpanded.value = saExpanded.value.filter(n => n !== sa.name)
      saAuto.value = saAuto.value.filter(n => n !== sa.name)
    }
  }
}, { immediate: true })
function onSaExpand(names) {
  saExpanded.value = names
}
</script>

<style scoped>
.user-skills { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; font-size: 12px; opacity: .8; }
.msg-wrapper { display: flex; flex-direction: column; gap: 5px; }
/* 用户消息：wrapper 撑满整行（时间/按钮贴真正的右边缘），宽度限制放在气泡上保持聊天气泡感；
   bot 回复（长文/表格/代码）放宽到接近全宽，避免右侧大片空白 */
.user-wrapper { align-self: stretch; align-items: flex-end; }
.bot-wrapper { width: 100%; max-width: 100%; align-self: stretch; align-items: flex-start; position: relative; flex-direction: row; gap: 11px; }
.assistant-mark { width: 34px; height: 34px; flex: 0 0 auto; border-radius: 9px; }
.assistant-content { flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: flex-start; gap: 6px; }
.assistant-heading { color: #263950; font-size: 14px; line-height: 1.4; font-weight: 650; padding-top: 1px; }
.file-list { width: 100%; max-width: 100%; align-self: stretch; min-width: 0; }
.report-archive-note { display: flex; align-items: center; gap: 8px; margin: 7px 0 2px; padding: 7px 10px; border: 1px solid #e6e9f3; border-radius: 9px; background: #fafbfe; color: #6c7488; font-size: 11px; }
.archive-mark { display: grid; width: 16px; height: 16px; flex: 0 0 auto; place-items: center; border-radius: 50%; background: #e7f5ed; color: #36875b; font-size: 10px; }
.report-archive-note :deep(.n-button) { margin-left: auto; color: #6558bf; }
.msg { padding: 12px 16px; border-radius: 14px; font-size: 15px; line-height: 1.75; overflow-wrap: anywhere; }
@keyframes msg-in {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}
.msg.user { align-self: flex-end; max-width: min(76%, 640px); padding: 10px 15px; background: #e7efff; color: #213e6b; border: 1px solid #d6e4ff; border-bottom-right-radius: 4px; }
.user-atts { display: flex; flex-direction: column; gap: 4px; margin-top: 6px; }
.user-att {
  background: #f4f7ff; border: 1px solid #cadbf8;
  border-radius: 6px; padding: 3px 8px; font-size: 12px;
  overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
}
.user-att-size { opacity: 0.75; }
.msg.bot { width: 100%; min-width: 0; align-self: flex-start; padding: 0; border: 0; border-radius: 0; background: transparent; color: #26364b; }
.msg.bot.has-desk-result { padding: 0; border: 0; background: transparent; box-shadow: none; }
.msg-meta { display: flex; align-items: center; gap: 4px; font-size: 11px; color: #66788e; }
.msg-copy { cursor: pointer; opacity: 0.8; transition: opacity 0.15s; font-size: 12px; line-height: 1; position: relative; border: 0; border-radius: 5px; padding: 5px; background: transparent; color: inherit; display: inline-flex; }
.msg-copy:hover { opacity: 1; }
.msg-copy:focus-visible, .eval-btn:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.msg-loading { font-size: 24px; line-height: 1; letter-spacing: 2px; color: #3b82f6; }
.loading-dot { animation: loading-pulse 1.4s infinite; opacity: 0; }
.loading-dot:nth-child(1) { animation-delay: 0s; }
.loading-dot:nth-child(2) { animation-delay: 0.2s; }
.loading-dot:nth-child(3) { animation-delay: 0.4s; }
@keyframes loading-pulse { 0%, 100% { opacity: 0; } 50% { opacity: 1; } }

/* markdown 排版 */
.md { min-width: 0; }
.md :deep(h1), .md :deep(h2), .md :deep(h3) { line-height: 1.35; margin: 16px 0 8px; font-weight: 650; color: #1c304a; }
.md :deep(h1) { font-size: 19px; } .md :deep(h2) { font-size: 17px; } .md :deep(h3) { font-size: 15px; }
.md :deep(p) { margin: 8px 0; }
.md :deep(> :first-child) { margin-top: 0; }
.md :deep(> :last-child) { margin-bottom: 0; }
.md :deep(ul), .md :deep(ol) { margin: 8px 0; padding-left: 22px; }
.md :deep(li) { margin: 4px 0; }
.md :deep(a) { color: #3b82f6; }
.md :deep(code) { background: #f1f5f9; padding: 1px 5px; border-radius: 4px; font-size: 12.5px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.md :deep(pre) { background: #1e293b; color: #e2e8f0; padding: 12px 14px; border-radius: 8px; overflow-x: auto; margin: 10px 0; }
.md :deep(pre code) { background: none; padding: 0; color: inherit; }
.md :deep(blockquote) { border-left: 3px solid #cbd5e1; margin: 8px 0; padding: 2px 12px; color: #64748b; }
.md :deep(table) { display: block; max-width: 100%; overflow-x: auto; border-collapse: collapse; margin: 10px 0; font-size: 13px; }
.md :deep(img) { max-width: 100%; height: auto; }
.md :deep(th), .md :deep(td) { border: 1px solid #e2e8f0; padding: 5px 10px; text-align: left; }
.md :deep(th) { background: #f8fafc; }
.md :deep(strong) { font-weight: 600; }

/* trace 折叠 */
.trace-collapse { align-self: stretch; }
.trace-badge { font-size: 12px; font-weight: 550; color: #53677f; }
.trace-count { font-size: 11px; color: #66788e; margin-left: 7px; }
.trace-collapse :deep(.n-collapse-item) { border-top: 0; }
.trace-collapse :deep(.n-collapse-item__header) { padding: 5px 0; }
.trace-item { margin-bottom: 6px; }
.think-box {
  font-size: 12.5px; color: #64748b; background: #f8fafc;
  border-left: 3px solid #cbd5e1; border-radius: 0 6px 6px 0; padding: 8px 12px; line-height: 1.65; white-space: pre-wrap;
}
.think-label { display: block; font-size: 11px; color: #94a3b8; margin-bottom: 3px; font-weight: 600; }
.tool-box {
  font-size: 12.5px; color: #334155; background: #f0f9ff; border: 1px solid #bae6fd;
  padding: 7px 12px; border-radius: 8px; line-height: 1.55;
}
.tool-box b { color: #0369a1; }
.tool-box pre { margin: 5px 0 0; background: #f0f9ff; border-radius: 6px; padding: 6px 9px; font-size: 11.5px; color: #334155; white-space: pre-wrap; word-break: break-word; max-height: 220px; overflow: auto; }
.tool-box.tool-error { background: #fef2f2; border-color: #fecaca; }
.tool-box.tool-error b { color: #b91c1c; }
.tool-box.tool-error pre { background: #fef2f2; color: #991b1b; }
.tool-status-err { color: #dc2626; font-weight: 600; }

/* 运行级错误卡 */
.msg-error {
  background: #fef2f2; border: 1px solid #fecaca; color: #b91c1c;
  border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 1.6;
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
}
.msg-status { margin-top: 8px; font-size: 12px; color: #64748b; }
.stopped-status { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

/* 子代理面板（默认收起，与思考/工具同款折叠） */
.subagent-collapse { margin-top: 6px; }
.subagent-badge { background: #f5f3ff; color: #7c3aed; }
.subagent-name { font-weight: 600; color: #5b21b6; margin-left: 6px; }
.subagent-status { margin-left: 8px; font-size: 11px; color: #94a3b8; }
.subagent-status.started { color: #d97706; }
.subagent-status.completed { color: #059669; }
.subagent-status.failed, .subagent-status.interrupted { color: #dc2626; }
.subagent-output { background: #f5f3ff; border-radius: 8px; padding: 8px 12px; font-size: 12.5px; color: #4c1d95; max-height: 320px; overflow: auto; }
.subagent-running { font-size: 12px; color: #8b5cf6; padding: 6px 2px; animation: subagent-pulse 1.6s ease-in-out infinite; }
@keyframes subagent-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.45; } }

/* 审批 */
.approval-card {
  align-self: stretch; background: #fffbeb; border: 1px solid #fcd34d;
  border-radius: 12px; padding: 14px 16px; font-size: 13px; color: #92400e;
  animation: msg-in 0.25s ease-out;
}
.approval-btns { margin-top: 8px; display: flex; gap: 8px; }
.approval-resolved { margin-top: 8px; font-weight: 500; }

/* 评价按钮 */
.eval-btn {
  cursor: pointer; display: inline-flex; align-items: center; justify-content: center;
  width: 28px; height: 28px; border-radius: 8px;
  color: #94a3b8; background: transparent; border: 0; padding: 0; transition: all 0.2s ease;
}
.eval-btn:hover { background: #f1f5f9; color: #475569; transform: scale(1.1); }
.eval-btn.evaluated-up { color: #10b981; background: #ecfdf5; }
.eval-btn.evaluated-down { color: #ef4444; background: #fef2f2; }
@media (max-width: 640px) {
  .bot-wrapper { gap: 8px; }
  .assistant-mark { width: 27px; height: 27px; border-radius: 7px; }
  .assistant-heading { font-size: 13px; }
  .msg { font-size: 14px; }
  .msg.user { max-width: 88%; padding: 8px 11px; }
}
@media (prefers-reduced-motion: reduce) {
  .loading-dot, .subagent-running, .approval-card { animation: none; }
  .msg-copy, .eval-btn { transition: none; }
  .eval-btn:hover { transform: none; }
}
</style>
