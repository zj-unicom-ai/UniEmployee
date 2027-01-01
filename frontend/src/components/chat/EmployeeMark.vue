<!-- 对话工作台内统一使用的数字员工标识 -->
<template>
  <span class="employee-mark" aria-hidden="true">
    <svg viewBox="0 0 32 32" fill="none">
      <path d="M15.5 5.5c.9 5.4 3.6 8.1 9 9-5.4.9-8.1 3.6-9 9-.9-5.4-3.6-8.1-9-9 5.4-.9 8.1-3.6 9-9Z" stroke="currentColor" stroke-width="2" stroke-linejoin="round" />
      <path d="M24 20v6m-3-3h6" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
    </svg>
  </span>
</template>

<style scoped>
.employee-mark {
  display: inline-grid;
  place-items: center;
  width: 100%;
  height: 100%;
  color: #285dc0;
  background: #eaf1ff;
  border: 1px solid #d8e5ff;
  border-radius: inherit;
  flex: 0 0 auto;
}
.employee-mark svg { width: 70%; height: 70%; }
</style>
