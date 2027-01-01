<template>
  <section class="report-page">
    <header><h2>经营分析看板</h2><button type="button" @click="back">返回</button></header>
    <p v-if="loading">正在加载看板…</p>
    <p v-else-if="error" role="alert">{{ error }}</p>
    <iframe v-else :srcdoc="documentHtml" title="经营分析看板"
            sandbox="allow-scripts allow-modals allow-downloads"></iframe>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import api from '../api.js'

const route = useRoute()
const router = useRouter()
const loading = ref(true)
const error = ref('')
const html = ref('')
let generation = 0
const documentHtml = computed(() => {
  const policy = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'\">"
  return html.value.replace(/<html([^>]*)>/i, `<html$1>${policy}`)
})
async function load() {
  const current = ++generation
  loading.value = true
  error.value = ''
  html.value = ''
  try {
    const { data } = await api.get(`/business-analysis/reports/${encodeURIComponent(route.params.filename)}`, { responseType: 'text' })
    if (current === generation) html.value = data
  } catch (e) {
    if (current === generation) error.value = e.response?.data?.detail || '看板不存在或无权访问。'
  } finally {
    if (current === generation) loading.value = false
  }
}
function back() { router.back() }
watch(() => route.params.filename, load, { immediate: true })
</script>

<style scoped>
.report-page { display: flex; flex-direction: column; min-height: 75vh; gap: 12px; }
header { display: flex; align-items: center; justify-content: space-between; }
button { cursor: pointer; padding: 7px 14px; }
iframe { width: 100%; min-height: 72vh; border: 1px solid #dce3ee; border-radius: 12px; background: white; }
</style>
