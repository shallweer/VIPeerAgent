<template>
  <a-card title="嵌入式问答 对话" :bordered="false">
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

// 单窗口顺序对话：无需子阶段 tabs

const records = ref<any[]>([])
const text = ref('')
const sending = ref(false)

async function loadHistory() {
  const res = await api.qaHistory(patient.name, patient.id)
  records.value = res.records || []
  if (res.current_stage) {
    patient.setProgress({ current_stage: res.current_stage })
    // 允许在 T1 阶段或 T0 阶段的高风险组进行嵌入式问答，其他情况跳转到心理咨询
    if (res.current_stage !== 'T1' && (res.current_stage !== 'T0' || patient.risk_group !== '高风险组')) {
      router.replace('/chat/psychological')
      return
    }
  }
}

async function onSend() {
  if (!text.value.trim()) return
  sending.value = true
  try {
    const res = await api.qaSend({ name: patient.name, patient_id: patient.id, text: text.value })
    text.value = ''
    if (res && res.human_review) {
      router.push('/review-wait')
      return
    }
    if (res && res.next === 'psychological') {
      router.push('/chat/psychological')
      return
    }
    await loadHistory()
  } finally {
    sending.value = false
  }
}


function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    onSend()
  }
}

onMounted(loadHistory)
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

