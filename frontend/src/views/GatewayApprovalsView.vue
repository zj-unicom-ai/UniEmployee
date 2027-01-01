<!-- 本人待处理的外部数字员工调用审批 -->
<template>
  <section class="approvals">
    <header>
      <div>
        <h2>待办审批</h2>
        <p>核对外部数字员工调用请求的工具和参数，处理后请回到发起任务的客户端。</p>
      </div>
      <n-button secondary :loading="loading" @click="load">刷新</n-button>
    </header>
    <n-alert v-if="error" type="error">{{ error }}</n-alert>
    <n-spin :show="loading">
      <article v-for="item in items" :key="item.approval_id">
        <strong>{{ item.employee_id }} 请求执行 {{ item.tool }}</strong>
        <p>审批编号 {{ item.approval_id }} · 有效期至 {{ item.expires_at }}</p>
        <pre>{{ JSON.stringify(item.args, null, 2) }}</pre>
        <div class="actions">
          <n-button :disabled="!!deciding" @click="decide(item, 'reject')">拒绝</n-button>
          <n-button type="primary" :disabled="!!deciding" @click="decide(item, 'approve')">批准</n-button>
        </div>
      </article>
      <n-empty v-if="!loading && !error && !items.length" description="暂无待办审批" />
    </n-spin>
  </section>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useMessage } from 'naive-ui'
import api from '../api.js'

const message = useMessage()
const items = ref([])
const loading = ref(false)
const deciding = ref('')
const error = ref('')

async function load() {
  loading.value = true
  error.value = ''
  try {
    const { data } = await api.get('/mcp-gateway/approvals')
    items.value = data.items || []
  } catch {
    error.value = '审批列表读取失败，请刷新重试。'
  } finally {
    loading.value = false
  }
}

async function decide(item, decision) {
  if (decision === 'approve' && !window.confirm(`确认允许 ${item.employee_id} 执行 ${item.tool}？`)) return
  deciding.value = item.approval_id
  try {
    await api.post(`/approvals/${encodeURIComponent(item.approval_id)}/decision`, { decision })
    message.success('审批已处理，请在发起任务的客户端查询结果')
    await load()
  } catch (exc) {
    const detail = exc.response?.data?.detail
    message.error(typeof detail === 'string' ? detail : '审批提交失败，请刷新后重试')
  } finally {
    deciding.value = ''
  }
}

onMounted(load)
</script>

<style scoped>
.approvals { max-width: 920px; margin: 0 auto; padding: 12px 8px 40px; }
header, .actions { display: flex; align-items: center; gap: 10px; }
header { justify-content: space-between; margin-bottom: 20px; }
h2 { margin: 0; }
p { color: #68788c; line-height: 1.6; }
article { margin: 12px 0; padding: 18px; border: 1px solid #dbe3ed; border-radius: 12px; }
pre { overflow: auto; padding: 12px; background: #f4f6f9; border-radius: 8px; }
.actions { justify-content: flex-end; }
</style>
