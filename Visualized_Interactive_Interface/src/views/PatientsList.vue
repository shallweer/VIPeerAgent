<template>
  <div class="container">
    <div class="card">
      <div style="display:flex;gap:8px;align-items:center;">
        <input class="input" v-model="keyword" placeholder="搜索患者（姓名-编号）" style="max-width:360px;" />
        <select class="input" v-model="stage" style="max-width:160px;">
          <option value="">全部阶段</option>
          <option v-for="s in stages" :key="s" :value="s">{{ s }}</option>
        </select>
        <select class="input" v-model="risk" style="max-width:160px;">
          <option value="">全部风险组</option>
          <option value="低风险组">低风险组</option>
          <option value="高风险组">高风险组</option>
          <option value="-">未知</option>
        </select>
        <button class="btn" @click="load()">刷新</button>
      </div>
    </div>
    <div class="card">
      <table class="table">
        <thead>
          <tr><th>患者</th><th>阶段</th><th>风险组</th><th>最近阶段时间</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="p in filtered" :key="p.label">
            <td>{{ p.label }}</td>
            <td>{{ p.current_stage }}</td>
            <td>{{ p.risk_group || '-' }}</td>
            <td>{{ lastTime(p.history) }}</td>
            <td>
              <router-link class="btn link" :to="`/admin/patients/${encodeURIComponent(p.label)}`">查看</router-link>
              <button class="btn link" style="margin-left:8px;color:#d4380d;" @click="onDelete(p.label)">删除</button>
            </td>
          </tr>
          <tr v-if="filtered.length===0"><td colspan="5" class="muted">暂无数据</td></tr>
        </tbody>
      </table>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { adminApi } from '@/services/admin'

const stages = ['T0','T1','T2','T3','T4']
const list = ref<any[]>([])
const keyword = ref('')
const stage = ref('')
const risk = ref('')

function lastTime(history: any[]){
  if (!Array.isArray(history) || history.length===0) return '-'
  return history[history.length-1]?.set_at || '-'
}

const filtered = computed(()=>{
  return list.value.filter(p=>{
    if (keyword.value && !p.label.includes(keyword.value)) return false
    if (stage.value && p.current_stage!==stage.value) return false
    const rg = p.risk_group || '-'
    if (risk.value && rg!==risk.value) return false
    return true
  })
})

async function load(){
  try{
    list.value = await adminApi.listPatients()
  }catch(e:any){
    console.error(e)
  }
}

async function onDelete(label: string){
  if (!label) return
  if (!confirm(`确认删除患者【${label}】的全部数据？此操作不可恢复！`)) return
  try{
    const result = await adminApi.deletePatient(label)
    if (result.status === 'partial') {
      alert(`警告：${result.message}\n\n已删除：\n${result.deleted.join('\n')}\n\n失败：\n${result.errors.join('\n')}`)
    } else {
      alert('删除成功')
    }
    await load()
  }catch(e:any){
    alert(e?.response?.data?.detail || '删除失败')
  }
}

onMounted(load)
</script>

