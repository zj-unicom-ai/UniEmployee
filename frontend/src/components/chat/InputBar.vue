<!-- 底部输入栏 + 附件选择 + 提示气泡 -->
<template>
  <div class="input-bar" :class="{ 'drop-active': dropActive, 'full-width-mode': fullWidth }"
       @dragover.prevent="dropActive = true" @dragenter.prevent="dropActive = true"
       @dragleave="onDragLeave" @drop.prevent="onDrop" @paste="onPaste">
    <div class="composer">
    <div v-if="dropActive" class="drop-hint">松开即可添加附件</div>
    <div v-if="pendingFiles.length" class="att-chips">
      <span v-for="(f, i) in pendingFiles" :key="i" class="att-chip" :title="f.name">
        <span class="att-name">{{ f.name }}</span>
        <span class="att-size">{{ fmtSize(f.size) }}</span>
        <button class="att-remove" type="button" :disabled="disabled || uploading"
                :aria-label="`移除附件 ${f.name}`" @click="removeFile(i)">×</button>
      </span>
    </div>
    <div class="input-row">
      <n-input
        v-model:value="text"
        type="textarea"
        class="composer-input"
        :bordered="false"
        :autosize="{ minRows: 1, maxRows: 6 }"
        placeholder="输入问题或任务说明…"
        :input-props="{ 'aria-label': '输入消息' }"
        @keydown.enter="onEnter"
        :disabled="disabled"
      />
    </div>
    <div class="composer-tools">
      <button class="att-btn" type="button" title="上传附件" aria-label="上传附件"
              :disabled="disabled || uploading" @click="pickFile">
        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m8 13 6.5-6.5a3.5 3.5 0 0 1 5 5l-8.3 8.3a5 5 0 0 1-7.1-7.1l8-8m-5.5 9.8 7.2-7.2" /></svg>
      </button>
      <span class="input-footer">Enter 发送 <i></i> Shift + Enter 换行</span>
      <n-popover v-if="hint" trigger="hover" placement="top-start" :width="340">
        <template #trigger>
          <button class="hint-icon" type="button" aria-label="查看建议问题">?</button>
        </template>
        <div style="white-space:pre-line;font-size:13px;line-height:1.7;max-height:300px;overflow-y:auto">{{ hint }}</div>
      </n-popover>
      <n-button v-if="sending" type="error" class="send-button stop-button"
                aria-label="停止生成" title="停止生成" @click="$emit('stop')">停止</n-button>
      <n-button v-else type="primary" class="send-button"
                :disabled="uploading || disabled || (!text.trim() && !pendingFiles.length)"
                :loading="uploading" @click="onSend">
        {{ uploading ? '上传中' : '发送' }}
        <template #icon><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14m-6-6 6 6-6 6" /></svg></template>
      </n-button>
    </div>
    </div>
    <input ref="fileInput" type="file" multiple hidden @change="onFilesPicked" />
  </div>
</template>

<script setup>
import { ref } from 'vue'

const props = defineProps({
  disabled: { type: Boolean, default: false },
  sending: { type: Boolean, default: false },
  fullWidth: { type: Boolean, default: false },
  hint: { type: String, default: '' },
  uploading: { type: Boolean, default: false },
})
const emit = defineEmits(['send', 'stop'])

const text = ref('')
const pendingFiles = ref([])
const fileInput = ref(null)
const dropActive = ref(false)

function pickFile() {
  fileInput.value?.click()
}

function onFilesPicked(e) {
  addFiles(Array.from(e.target.files || []))
  e.target.value = '' // 允许重复选择同一文件
}

function addFiles(files) {
  if (props.disabled || props.uploading) return
  const seen = new Set(pendingFiles.value.map(f => `${f.name}:${f.size}:${f.lastModified}`))
  for (const file of files) {
    if (pendingFiles.value.length >= 5) break
    const key = `${file.name}:${file.size}:${file.lastModified}`
    if (!seen.has(key)) { pendingFiles.value.push(file); seen.add(key) }
  }
}

function onDrop(e) {
  dropActive.value = false
  addFiles(Array.from(e.dataTransfer?.files || []))
}

function onDragLeave(e) {
  if (!e.currentTarget.contains(e.relatedTarget)) dropActive.value = false
}

function onPaste(e) {
  if (props.disabled || props.uploading) return
  const files = Array.from(e.clipboardData?.items || [])
    .filter(item => item.kind === 'file')
    .map(item => item.getAsFile())
    .filter(Boolean)
  if (files.length) { e.preventDefault(); addFiles(files) }
}

function removeFile(i) {
  pendingFiles.value.splice(i, 1)
}

function onEnter(e) {
  if (e.isComposing || e.keyCode === 229 || e.shiftKey) return
  e.preventDefault()
  onSend()
}

function fmtSize(n) {
  if (!n) return ''
  if (n >= 1024 * 1024) return (n / 1024 / 1024).toFixed(1) + 'MB'
  if (n >= 1024) return Math.round(n / 1024) + 'KB'
  return n + 'B'
}

function onSend() {
  const v = text.value.trim()
  if ((!v && !pendingFiles.value.length) || props.disabled || props.uploading) return
  const files = pendingFiles.value.slice()
  emit('send', v, files, () => {
    text.value = ''
    pendingFiles.value = []
  })
}

function sendText(value) {
  text.value = String(value || '')
  onSend()
}

defineExpose({ sendText })
</script>

<style scoped>
.input-bar {
  padding: 10px clamp(16px, 3vw, 48px) max(16px, env(safe-area-inset-bottom));
  background: #f6f8fb;
}
.composer {
  position: relative;
  width: min(100%, 920px);
  margin: 0 auto;
  padding: 12px 14px 10px;
  background: #fff;
  border: 1px solid #d5dfea;
  border-radius: 14px;
  box-shadow: 0 2px 6px rgba(30, 49, 76, .05), 0 8px 24px rgba(30, 49, 76, .04);
}
.full-width-mode .composer { width: 100%; }
.composer:focus-within { border-color: #91b3ef; box-shadow: 0 0 0 3px rgba(59, 130, 246, .10); }
.drop-hint {
  position: absolute; inset: 0; z-index: 2; display: grid; place-items: center;
  border: 2px dashed #6997e6; border-radius: 13px; background: rgba(239, 246, 255, .97);
  color: #2459b5; font-weight: 600; pointer-events: none;
}
.input-row :deep(.n-input) { width: 100%; }
.input-row :deep(.n-input__textarea-el),
.input-row :deep(.n-input__textarea-mirror),
.input-row :deep(.n-input__placeholder) {
  font-size: 15px; line-height: 1.6;
  padding-top: 0; padding-bottom: 0;
}
.input-row :deep(.n-input__textarea-el) { color: #24364d; }
.input-row :deep(.n-input__placeholder) { color: #748397; }
.composer-tools { display: flex; align-items: center; gap: 8px; margin-top: 9px; }
.att-btn {
  display: inline-flex; align-items: center; justify-content: center;
  width: 32px; height: 32px; flex: 0 0 auto;
  border: 1px solid #e0e7ef; border-radius: 8px; background: #fff; color: #4d6077; cursor: pointer;
}
.att-btn svg, .send-button svg {
  width: 17px; height: 17px; fill: none; stroke: currentColor;
  stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round;
}
.att-btn:hover:not(:disabled) { color: #2459b5; background: #f2f6ff; border-color: #c8d9f5; }
.att-btn:disabled, .att-remove:disabled { cursor: not-allowed; opacity: .5; }
.input-footer { display: inline-flex; align-items: center; gap: 7px; color: #718096; font-size: 11px; white-space: nowrap; }
.input-footer i { width: 3px; height: 3px; border-radius: 50%; background: #9aa8b8; }
.send-button { flex-shrink: 0; min-width: 76px; margin-left: auto; }
.att-chips { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
.att-chip {
  display: inline-flex; align-items: center; gap: 6px; max-width: 260px;
  background: #f0f5ff; border: 1px solid #d6e4fa; color: #315994;
  border-radius: 7px; padding: 3px 7px; font-size: 12px;
}
.att-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.att-size { color: #65788f; flex-shrink: 0; }
.att-remove { cursor: pointer; color: #65788f; flex-shrink: 0; width: 22px; height: 22px; border: 0; border-radius: 5px; background: transparent; font-size: 17px; line-height: 1; }
.att-remove:hover { color: #b91c1c; }
.att-remove:focus-visible, .att-btn:focus-visible, .hint-icon:focus-visible { outline: 2px solid #2563eb; outline-offset: 2px; }
.hint-icon { width: 25px; height: 25px; border: 0; border-radius: 50%; color: #52657c; background: #edf2f7; cursor: pointer; }
@media (max-width: 640px) {
  .input-bar { padding: 8px 12px max(10px, env(safe-area-inset-bottom)); }
  .composer { padding: 10px 10px 8px; border-radius: 12px; }
  .input-footer { font-size: 10px; gap: 4px; }
  .send-button { min-width: 60px; }
}
@media (max-width: 360px) {
  .input-footer { display: none; }
}
</style>
