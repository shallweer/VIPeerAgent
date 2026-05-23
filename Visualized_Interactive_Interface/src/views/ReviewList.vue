<template>
  <div class="container">
    <div class="card">
      <table class="table">
        <thead>
          <tr><th>患者</th><th>触发来源</th><th>风险等级</th><th>原因</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="p in list" :key="p.label">
            <td>{{ p.label }}</td>
            <td>{{ p.source_label || p.source || '-' }}</td>
            <td>{{ p.risk_level || '-' }}</td>
            <td>{{ p.reason || '-' }}</td>
            <td>
              <router-link class="btn link" :to="`/admin/review/${encodeURIComponent(p.label)}`">审核</router-link>
            </td>
          </tr>
          <tr v-if="list.length===0"><td colspan="5" class="muted">暂无需要人工审核的患者</td></tr>
        </tbody>
      </table>
      <div style="display:flex;justify-content:flex-end;margin-top:12px;">
        <button class="btn" @click="load">刷新</button>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
import { ref, onMounted, watch } from 'vue'
import { useRoute } from 'vue-router'
import { adminApi } from '@/services/admin'

const route = useRoute()
const list = ref<any[]>([])

async function load(){
  try{
    list.value = await adminApi.listReviewPatients()
  }catch(e:any){
    console.error(e)
  }
}

onMounted(load)
// 当从审核详情页返回并带有不同的查询参数（如 ts）时，自动刷新列表
watch(() => route.fullPath, () => {
  load()
})
</script>
