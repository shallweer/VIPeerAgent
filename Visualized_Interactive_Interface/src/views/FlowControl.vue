<template>
  <div class="container">
    <div class="card">
      <h3 style="margin:0;font-size:18px;">患者流程控制</h3>
      <table class="table" style="margin-top:8px;">
        <thead>
          <tr>
            <th>患者</th>
            <th>当前环节</th>
            <th>下一环节</th>
            <th>计划启动时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="p in patients" :key="p.label">
            <td>{{ p.label }}</td>
            <td>{{ p.current_flow_stage }} - {{ p.current_flow_module }}</td>
            <td>{{ p.next_module }}</td>
            <td>{{ p.unlock_at }}</td>
            <td>
              <a-button type="link" @click="edit(p)">编辑</a-button>
            </td>
          </tr>
          <tr v-if="patients.length === 0">
            <td colspan="5" class="muted">暂无数据</td>
          </tr>
        </tbody>
      </table>
    </div>

    <a-modal 
      v-model:visible="editing" 
      title="编辑流程时间" 
      ok-text="保存"
      cancel-text="取消"
      @ok="save"
      @cancel="editing=false"
    >
      <a-form>
        <a-form-item label="患者">
          <a-input :value="currentPatient.label" disabled />
        </a-form-item>
        <a-form-item label="当前环节">
          <a-input :value="currentPatient.current_flow_stage + ' - ' + currentPatient.current_flow_module" disabled />
        </a-form-item>
        <a-form-item label="下一环节">
          <a-input :value="currentPatient.next_module" disabled />
        </a-form-item>
        <a-form-item label="设置解锁时间">
          <input 
            type="datetime-local" 
            v-model="unlockDateTime" 
            :min="minDateTime"
            style="width:100%;padding:4px 11px;border:1px solid #d9d9d9;border-radius:6px;font-size:14px;"
          />
          <div style="margin-top:8px;">
            <a-button type="primary" size="small" @click="unlockNow">立即解锁</a-button>
            <span style="margin-left:8px;color:#999;font-size:12px;">点击后患者可立即进入下一环节</span>
          </div>
          <div style="margin-top:8px;color:#999;font-size:12px;">
            完成时间：{{ currentPatient.finish_time || '-' }}
          </div>
        </a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { adminApi } from '@/services/admin'
import { message } from 'ant-design-vue'

const patients = ref<any[]>([])
const editing = ref(false)
const currentPatient = ref<any>({})
const unlockDateTime = ref('')
const minDateTime = ref('')

async function loadPatients() {
  try {
    const res = await adminApi.listFlowControl()
    patients.value = res
  } catch (e: any) {
    message.error(e?.response?.data?.detail || '加载失败')
  }
}

function edit(patient: any) {
  currentPatient.value = { ...patient }
  
  // 获取完成时间并设置为最小可选时间
  const finishTime = patient.finish_time || ''
  if (finishTime) {
    // 转换为 datetime-local 格式 (YYYY-MM-DDTHH:MM:SS)
    minDateTime.value = finishTime.replace(' ', 'T')
  } else {
    minDateTime.value = ''
  }
  
  // 设置默认解锁时间
  const unlockAt = patient.unlock_at || ''
  if (unlockAt && unlockAt !== '-') {
    // 优先使用计划的解锁时间（按流程规则计算的时间），保留到秒
    unlockDateTime.value = unlockAt.replace(' ', 'T')
  } else if (finishTime) {
    // 如果没有计划时间，使用完成时间+3天（默认规则）
    const finish = new Date(finishTime)
    finish.setDate(finish.getDate() + 3)
    const year = finish.getFullYear()
    const month = String(finish.getMonth() + 1).padStart(2, '0')
    const day = String(finish.getDate()).padStart(2, '0')
    const hours = String(finish.getHours()).padStart(2, '0')
    const minutes = String(finish.getMinutes()).padStart(2, '0')
    const seconds = String(finish.getSeconds()).padStart(2, '0')
    unlockDateTime.value = `${year}-${month}-${day}T${hours}:${minutes}:${seconds}`
  } else {
    // 兜底：当前本地时间
    const now = new Date()
    const year = now.getFullYear()
    const month = String(now.getMonth() + 1).padStart(2, '0')
    const day = String(now.getDate()).padStart(2, '0')
    const hours = String(now.getHours()).padStart(2, '0')
    const minutes = String(now.getMinutes()).padStart(2, '0')
    const seconds = String(now.getSeconds()).padStart(2, '0')
    unlockDateTime.value = `${year}-${month}-${day}T${hours}:${minutes}:${seconds}`
  }
  
  editing.value = true
}

function unlockNow() {
  // 设置为当前本地时间
  const now = new Date()
  const year = now.getFullYear()
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  const hours = String(now.getHours()).padStart(2, '0')
  const minutes = String(now.getMinutes()).padStart(2, '0')
  const seconds = String(now.getSeconds()).padStart(2, '0')
  unlockDateTime.value = `${year}-${month}-${day}T${hours}:${minutes}:${seconds}`
  message.info('已设置为当前时间，点击"保存"后立即生效')
}

async function save() {
  if (!unlockDateTime.value) {
    message.warning('请选择解锁时间')
    return
  }
  
  try {
    // 转换为后端格式 (YYYY-MM-DD HH:MM:SS) —— datetime-local 自带到秒
    const unlockAt = unlockDateTime.value.replace('T', ' ')
    
    await adminApi.updateFlowControl(currentPatient.value.label, {
      unlock_at: unlockAt
    })
    message.success('保存成功，患者刷新页面后将自动进入下一环节')
    editing.value = false
    loadPatients()
  } catch (e: any) {
    message.error(e?.response?.data?.detail || '保存失败')
  }
}

onMounted(loadPatients)
</script>
