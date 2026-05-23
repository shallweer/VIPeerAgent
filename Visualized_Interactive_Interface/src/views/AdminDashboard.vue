<template>
  <div class="container">
    <div class="row">
      <div class="col">
        <div class="card">
          <div style="display:flex;align-items:center;justify-content:space-between;">
            <div>
              <div class="muted">患者总数</div>
              <div style="font-size:28px;font-weight:700;">{{ stats.totalPatients }}</div>
            </div>
            <div class="badge">当前时间：{{ now }}</div>
          </div>
        </div>
      </div>
      <div class="col">
        <div class="card">
          <div class="muted">待人工审核</div>
          <div style="font-size:28px;font-weight:700;">{{ stats.reviewCount }}</div>
        </div>
      </div>
      <div class="col">
        <div class="card">
          <div class="muted">阶段分布</div>
          <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:8px;">
            <span class="badge" v-for="s in stageKeys" :key="s">{{ s }}：{{ stats.stageDist[s] || 0 }}</span>
          </div>
        </div>
      </div>
    </div>

    <div class="card">
      <div style="display:flex;align-items:center;justify-content:space-between;">
        <h3 style="margin:0;font-size:18px;">最近患者</h3>
        <router-link class="btn" to="/admin/patients">查看全部</router-link>
      </div>
      <table class="table" style="margin-top:8px;">
        <thead><tr><th>患者</th><th>阶段</th><th>风险组</th><th>操作</th></tr></thead>
        <tbody>
          <tr v-for="p in recent" :key="p.label">
            <td>{{ p.label }}</td>
            <td>{{ p.current_stage }}</td>
            <td>{{ p.risk_group || '-' }}</td>
            <td><router-link class="btn link" :to="`/admin/patients/${encodeURIComponent(p.label)}`">查看</router-link></td>
          </tr>
          <tr v-if="recent.length===0"><td colspan="4" class="muted">暂无数据</td></tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref, computed } from 'vue'
import { adminApi } from '@/services/admin'

const stats = reactive({ totalPatients: 0, reviewCount: 0, stageDist: {} as Record<string, number> })
const stageKeys = ['T0','T1','T2','T3','T4']
const recent = ref<any[]>([])
const now = computed(() => new Date().toLocaleString())

onMounted(async () => {
  try {
    const [patients, review] = await Promise.all([
      adminApi.listPatients(),
      adminApi.listReviewPatients()
    ])
    stats.totalPatients = patients.length
    stats.reviewCount = review.length
    const dist: Record<string, number> = {}
    for (const p of patients) {
      dist[p.current_stage] = (dist[p.current_stage] || 0) + 1
    }
    stats.stageDist = dist
    recent.value = patients.slice(-5)
  } catch (e: any) {
    console.error(e)
  }
})
</script>

