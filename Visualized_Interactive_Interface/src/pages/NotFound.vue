<template>
  <div style="display:flex;align-items:center;justify-content:center;height:60vh;flex-direction:column;gap:12px">
    <a-result status="404" title="页面不存在" sub-title="您访问的页面不存在或已被移动。">
      <template #extra>
        <a-button type="primary" @click="$router.push('/enroll')">返回首页</a-button>
      </template>
    </a-result>
  </div>
</template>

<script setup lang="ts">
</script>

