<template>
  <a-card title="专业转诊 对话" :bordered="false">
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
      <div style="display:flex;gap:8px;margin-top:8px">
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

const patient = usePatientStore()
const router = useRouter()
const displayStage = computed(() => patient.displayStage)
const label = computed(() => `${patient.name}-${patient.id}`)

const records = ref<any[]>([])
const text = ref('')
const sending = ref(false)

async function loadHistory() {
  const res = await api.prHistory(patient.name, patient.id)
  records.value = res.records || []
  if (res.current_stage) {
    patient.setProgress({ current_stage: res.current_stage })
  }
}

async function onSend() {
  if (!text.value.trim()) return
  sending.value = true
  try {
    const res = await api.prSend({ name: patient.name, patient_id: patient.id, text: text.value })
    text.value = ''
    if (res && res.human_review) {
      // 触发敏感词后，立即进入人工审核等待页
      router.push('/review-wait')
      return
    }
    await loadHistory()
  } finally {
    sending.value = false
  }
}

async function onEnd() {
  const res = await api.prEnd({ name: patient.name, patient_id: patient.id })
  if (res && res.next === 'done') {
    router.push('/end-referral')
  } else {
    router.push('/t0')
  }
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
.chat-row{margin-bottom:8px}
.msg{display:flex;gap:8px;align-items:flex-start}
.msg .name{font-weight:600;min-width:120px;color:#666}
.msg .bubble{background:#f6f6f6;border-radius:6px;padding:8px 12px;line-height:1.6;white-space:pre-wrap;word-break:break-word}
.msg.user{justify-content:flex-end}
.msg.user .bubble{background:#e6f4ff}
</style>

