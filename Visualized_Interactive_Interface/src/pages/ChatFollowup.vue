<template>
  <a-card title="加强随访 对话" :bordered="false">
    <div style="margin-bottom:8px;color:#888">当前阶段：{{ displayStage }}</div>
    <div class="chat-box">
      <div v-for="(item, idx) in records" :key="idx" class="chat-row">
        <div v-if="item['小慰']" class="msg assistant">
          <div class="name">小慰</div>
          <div class="bubble">{{ item['小慰'] }}</div>
        </div>
        <div v-if="item[label]" class="msg user">
          <div class="name">{{ label }}</div>
          <div class="bubble">{{ item[label] }}</div>
        </div>
      </div>
    </div>
    <div class="input-row">
      <a-textarea v-model="text" :rows="3" placeholder="请输入...（Enter发送，Shift+Enter换行）" @keydown="onKeydown" />
      <div style="display:flex;gap:8px;margin-top:8px;justify-content:flex-end">
        <a-button type="primary" :loading="sending" :disabled="sending" @click="onSend">发送</a-button>
        <a-button danger :disabled="sending" @click="onEnd">结束当前对话</a-button>
      </div>
    </div>
  </a-card>
</template>

<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { usePatientStore } from '../stores/patient'
import { useFollowupStore } from '../stores/followup'

const patient = usePatientStore()
const followup = useFollowupStore()
const router = useRouter()
const displayStage = computed(() => patient.displayStage)
const label = computed(() => `${patient.name}-${patient.id}`)

const records = ref<any[]>([])
const text = ref('')
const sending = ref(false)

async function loadHistory() {
  const res = await api.efuHistory(patient.name, patient.id)
  records.value = res.records || []
  if (res.current_stage) {
    patient.setProgress({ current_stage: res.current_stage })
  }
}

async function onSend() {
  if (!text.value.trim()) return
  sending.value = true
  try {
    const res = await api.efuSend({ name: patient.name, patient_id: patient.id, text: text.value })
    text.value = ''
    await loadHistory()
    if (res.human_review) {
      router.push('/review-wait')
      return
    }
  } finally {
    sending.value = false
  }
}

async function onEnd() {
  const res = await api.efuEnd({ name: patient.name, patient_id: patient.id })
  
  // 新流程：结束后进入文章推送页
  if (res.next === 'psychological') {
    // 将推送信息存储到followup store，然后跳转到推文推送界面
    followup.setPush(res.push_text || '', patient.displayStage, res.urls || [])
    router.push({
      path: '/followup-push',
      query: {
        // 告知推送页，完成后返回心理咨询页
        next: 'psychological',
        displayStage: res.display_stage || '',  // 前端应该显示的阶段（上一个阶段）
        hideEndButton: res.hide_end_button ? '1' : '0',
        pushText: res.push_text || '',
        urls: JSON.stringify(res.urls || [])
      }
    })
    return
  }

  // 兼容旧流程或其他情况
  if (res.next === 'stage' && res.stage) {
    followup.setPush(res.push_text || '', res.stage, res.urls || [])
    router.push({
      path: '/followup-push',
      query: {
        nextStage: res.stage,
        pushText: res.push_text || '',
        urls: JSON.stringify(res.urls || [])
      }
    })
    return
  }
  if (res.next === 'done') {
    router.push({ path: '/end', query: { message: encodeURIComponent(res.message || '') } })
    return
  }
  // 兜底：回到T0待办页
  router.push('/t0')
}

onMounted(loadHistory)

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    onSend()
  }
}
</script>

<style scoped>
.chat-box{border:1px solid #eee;border-radius:8px;padding:12px;max-height:50vh;overflow:auto;margin-bottom:12px}
.chat-row{margin-bottom:24px}
.chat-row .msg + .msg{margin-top:12px}
.msg{display:flex;gap:8px;align-items:flex-start}
.msg .name{font-weight:600;min-width:120px;color:#666}
.msg .bubble{background:#f6f6f6;border-radius:6px;padding:8px 12px;line-height:1.6}
.msg.user{justify-content:flex-end}
.msg.user .bubble{background:#e6f4ff}
</style>

