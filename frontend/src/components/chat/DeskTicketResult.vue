<!-- 知应本人工单的结构化查询结果。详情操作由对话工作台发送。 -->
<template>
  <section class="ticket-result" aria-label="知应工单查询结果">
    <header class="ticket-header">
      <span class="ticket-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
          <path d="M6 3.5h9l4 4v13H6a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2Z"/>
          <path d="M14 3.5v5h5M8 12h7M8 16h7"/>
        </svg>
      </span>
      <div class="ticket-heading">
        <h3>知应工单</h3>
        <p>{{ scopeLabel }}</p>
      </div>
      <span class="ticket-total">{{ items.length }} 条</span>
    </header>

    <div v-if="items.length" class="ticket-filters" role="group" aria-label="按状态筛选">
      <button v-for="filter in filters" :key="filter.name" type="button"
              :class="{ selected: active === filter.name }" :aria-pressed="active === filter.name"
              @click="selectFilter(filter.name)">
        {{ filter.name }} <span>{{ filter.count }}</span>
      </button>
    </div>

    <ul v-if="visible.length" class="ticket-list">
      <li v-for="ticket in visible" :key="ticket.id" class="ticket-row">
        <div class="ticket-main">
          <div class="ticket-meta">
            <span class="ticket-id">{{ ticketId(ticket.id) }}</span>
            <span v-if="ticket.department">{{ ticket.department }}</span>
            <time v-if="ticket.updated && dateLabel(ticket.updated)" :datetime="isoDate(ticket.updated)">
              更新于 {{ dateLabel(ticket.updated) }}
            </time>
          </div>
          <div class="ticket-title">{{ ticket.title }}</div>
        </div>
        <div class="ticket-actions">
          <span class="status-badge" :class="statusClass(ticket.status)">
            <i aria-hidden="true"></i>{{ ticket.status }}
          </span>
          <button v-if="actions" type="button" class="detail-button" :disabled="busy"
                  :aria-label="'查看工单 ' + ticketId(ticket.id) + ' 详情'" @click="$emit('detail', ticket.id)">
            详情
            <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true">
              <path d="m6 3 5 5-5 5" stroke-linecap="round" stroke-linejoin="round"/>
            </svg>
          </button>
        </div>
      </li>
    </ul>
    <p v-else class="ticket-empty">{{ result.scope === '全部' ? '暂无工单' : '暂无' + result.scope + '工单' }}</p>

    <footer v-if="filtered.length > initialLimit" class="ticket-footer">
      <button type="button" @click="expanded = !expanded">
        {{ expanded ? '收起列表' : '展开全部 ' + filtered.length + ' 条' }}
      </button>
    </footer>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'

const props = defineProps({
  result: { type: Object, required: true },
  actions: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
})
defineEmits(['detail'])

const initialLimit = 8
const active = ref('全部')
const expanded = ref(false)
const items = computed(() => Array.isArray(props.result.items) ? props.result.items : [])
const scopeLabel = computed(() => props.result.scope === '全部' ? '本人全部工单' : '本人' + props.result.scope + '工单')
const statusOrder = ['待受理', '处理中', '待确认', '已办结']
const filters = computed(() => {
  const counts = new Map()
  for (const item of items.value) counts.set(item.status, (counts.get(item.status) || 0) + 1)
  const statuses = [...statusOrder.filter(s => counts.has(s)), ...[...counts.keys()].filter(s => !statusOrder.includes(s))]
  return [{ name: '全部', count: items.value.length }, ...statuses.map(name => ({ name, count: counts.get(name) }))]
})
const filtered = computed(() => active.value === '全部' ? items.value : items.value.filter(t => t.status === active.value))
const visible = computed(() => expanded.value ? filtered.value : filtered.value.slice(0, initialLimit))

watch(() => props.result, () => { active.value = '全部'; expanded.value = false })
function selectFilter(name) { active.value = name; expanded.value = false }
function ticketId(id) { return 'WO-' + String(id).padStart(5, '0') }
function statusClass(status) {
  return { '待受理': 'waiting', '处理中': 'processing', '待确认': 'review', '已办结': 'closed' }[status] || 'unknown'
}
function isoDate(value) {
  const d = new Date(value)
  return Number.isNaN(d.getTime()) ? '' : d.toISOString()
}
function dateLabel(value) {
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return ''
  const options = { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }
  if (d.getFullYear() !== new Date().getFullYear()) options.year = 'numeric'
  return new Intl.DateTimeFormat('zh-CN', options).format(d)
}
</script>

<style scoped>
.ticket-result {
  width: min(100%, 820px);
  box-sizing: border-box;
  overflow: hidden;
  color: #24354c;
  background: #fff;
  border: 1px solid #dbe4ef;
  border-radius: 14px;
  line-height: 1.45;
}
.ticket-header { display: flex; align-items: center; gap: 11px; padding: 16px 18px 13px; }
.ticket-icon {
  display: grid; place-items: center; flex: 0 0 38px; height: 38px;
  color: #2563c9; background: #eaf2ff; border-radius: 10px;
}
.ticket-icon svg { width: 22px; height: 22px; }
.ticket-heading { min-width: 0; flex: 1; }
.ticket-heading h3 { margin: 0; font-size: 16px; font-weight: 650; color: #1e3048; }
.ticket-heading p { margin: 2px 0 0; color: #61738b; font-size: 12px; }
.ticket-total { color: #40546e; background: #f1f5f9; border-radius: 6px; padding: 4px 9px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.ticket-filters { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 18px 13px; }
.ticket-filters button, .ticket-footer button, .detail-button {
  font: inherit; cursor: pointer; background: transparent; border: 0;
}
.ticket-filters button {
  padding: 4px 9px; border: 1px solid #dce4ee; border-radius: 7px;
  color: #52657c; font-size: 12px; background: #fff;
}
.ticket-filters button span { margin-left: 3px; font-variant-numeric: tabular-nums; }
.ticket-filters button.selected { border-color: #b6cff9; background: #edf4ff; color: #215fc2; font-weight: 600; }
.ticket-list { padding: 0; margin: 0; list-style: none; border-top: 1px solid #e6ebf2; }
.ticket-row { display: flex; align-items: center; gap: 16px; padding: 12px 18px; }
.ticket-row + .ticket-row { border-top: 1px solid #e8edf4; }
.ticket-main { flex: 1; min-width: 0; }
.ticket-meta { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 10px; color: #687b91; font-size: 11px; }
.ticket-id { color: #3264a8; font-weight: 600; font-variant-numeric: tabular-nums; }
.ticket-title { margin-top: 3px; color: #27374c; font-size: 14px; font-weight: 550; overflow-wrap: anywhere; }
.ticket-actions { display: flex; align-items: center; gap: 10px; flex: 0 0 auto; }
.status-badge { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; padding: 3px 8px; border-radius: 20px; font-size: 12px; font-weight: 550; }
.status-badge i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.waiting { color: #915b13; background: #fff3d9; }
.processing { color: #245cb1; background: #e7f0ff; }
.review { color: #6741a3; background: #f0eaff; }
.closed { color: #28704b; background: #e3f4e9; }
.unknown { color: #53647a; background: #eef2f6; }
.detail-button, .ticket-footer button { color: #2563c9; font-size: 12px; font-weight: 550; }
.detail-button { display: inline-flex; align-items: center; gap: 2px; padding: 5px 1px; }
.detail-button svg { width: 13px; height: 13px; }
.detail-button:disabled { opacity: .45; cursor: not-allowed; }
.ticket-footer { border-top: 1px solid #e6ebf2; padding: 10px 18px; }
.ticket-footer button { padding: 3px 0; }
.ticket-empty { margin: 0; padding: 18px; border-top: 1px solid #e6ebf2; color: #61738b; font-size: 13px; }
button:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
@media (max-width: 560px) {
  .ticket-header { padding: 12px 12px 10px; }
  .ticket-filters { padding: 0 12px 10px; }
  .ticket-row { align-items: flex-start; flex-direction: column; gap: 7px; padding: 11px 12px; }
  .ticket-actions { width: 100%; justify-content: space-between; }
}
</style>
