<template>
  <a-card title="心理咨询 对话" :bordered="false">
    <div style="margin-bottom:8px;color:#888">
      当前阶段：{{ viewStage || displayStage }}
    </div>
    <!-- 仅在确认to do list后显示下一环节启动时间 -->
    <div v-if="sessionCompleted && nextUnlockInfo && !nextUnlockInfo.unlocked" style="margin-bottom:8px;padding:8px;background:#fff7e6;border:1px solid #ffd591;border-radius:4px;color:#d46b08;">
      <strong>📅 下一环节启动时间：</strong>{{ nextUnlockInfo.unlock_at }} （{{ nextUnlockInfo.next_module }}）
    </div>
    <div class="chat-box" ref="chatBoxRef">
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
      <a-textarea v-model:value="text" :rows="3" placeholder="请输入...（Enter发送，Shift+Enter换行）" @keydown="onKeydown" />
      <div style="display:flex;gap:8px;margin-top:8px;justify-content:flex-end">
        <a-button type="primary" :loading="sending" :disabled="sending" @click="onSend">发送</a-button>
        <!-- 默认：只有在未完成to do list确认时显示结束对话按钮。
             但若从推文推送页回看上一阶段（hideEndButton=1），则强制隐藏。 -->
        <a-button v-if="(!forceHideEndButton) && (isT4 || !sessionCompleted)" danger :disabled="sending" @click="onEnd">结束当前对话</a-button>
      </div>
    </div>

    <!-- to-do-list 确认对话框 -->
    <a-modal 
      v-model:visible="showConfirmModal" 
      title="确认 to-do-list 任务" 
      ok-text="确定"
      cancel-text="取消"
      @ok="onConfirmTodo" 
      @cancel="showConfirmModal=false"
    >
      <p>{{ confirmPrompt }}</p>
      <div v-if="todoTasks.length > 0" style="margin-top:12px;">
        <p style="font-weight:600;">任务列表：</p>
        <ul>
          <li v-for="(task, idx) in todoTasks" :key="idx">{{ task }}</li>
        </ul>
      </div>
      <p style="margin-top:12px;color:#666;">点击"确定"后，本环节将完成，您可以继续与小慰聊天。3天后可以进入加强随访环节。</p>
    </a-modal>
  </a-card>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref, computed, nextTick } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { api } from '../api'
import { usePatientStore } from '../stores/patient'
import { message } from 'ant-design-vue'

const patient = usePatientStore()
const router = useRouter()
const route = useRoute()
const displayStage = computed(() => patient.displayStage)
const label = computed(() => `${patient.name}-${patient.id}`)

const records = ref<any[]>([])
const text = ref('')
const sending = ref(false)
const chatBoxRef = ref<HTMLDivElement | null>(null)
const sessionCompleted = ref(false)
const showConfirmModal = ref(false)
const confirmPrompt = ref('')
const todoTasks = ref<string[]>([])
const currentStage = ref('')
const nextUnlockInfo = ref<any>(null)
const actualStage = ref('')  // 后台实际阶段
const viewStage = ref('')  // 前端显示阶段
const forceHideEndButton = ref(false)
const isT4 = computed(() => (viewStage.value || displayStage.value) === 'T4')
let checkUnlockTimer: any = null

function scrollToBottom() {
  nextTick(() => {
    try {
      const el = (chatBoxRef.value as any) as HTMLElement
      if (el) {
        el.scrollTop = el.scrollHeight
      }
    } catch {}
  })
}

async function loadHistory() {
  // 检查URL参数中是否指定了要显示的阶段
  const q = route.query || {}
  const displayStageParam = q.displayStage as string
  const hideEndBtnParam = q.hideEndButton as string
  forceHideEndButton.value = hideEndBtnParam === '1'
  
  // 如果指定了displayStage，使用指定的阶段读取对话记录
  let res
  if (displayStageParam) {
    // 读取指定阶段的对话记录
    res = await api.pcdHistoryByStage(patient.name, patient.id, displayStageParam)
    console.log(`[心理咨询] 显示阶段 ${displayStageParam} 的对话记录`)
  } else {
    // 默认读取当前阶段的对话记录
    res = await api.pcdHistory(patient.name, patient.id)
  }
  
  records.value = res.records || []
  
  // 更新实际阶段和显示阶段
  actualStage.value = res.current_stage || 'T0'
  viewStage.value = res.display_stage || res.current_stage || 'T0'
  
  if (res.current_stage) {
    patient.setProgress({ current_stage: res.current_stage })
  }
  
  console.log(`[心理咨询] 实际阶段: ${actualStage.value}, 显示阶段: ${viewStage.value}`)
  
  // 获取下一环节解锁信息
  nextUnlockInfo.value = res.next_unlock_info || null

  // 如果有下一环节信息，说明本阶段咨询已完成（确认 to-do-list）
  // 隐藏结束按钮，启动定时检查；不在这里立即跳转，等待定时器统一处理
  if (nextUnlockInfo.value) {
    sessionCompleted.value = true
    startCheckUnlock()
  }

  scrollToBottom()
}

async function onSend() {
  const content = text.value.trim()
  if (!content || sending.value) return
  const q = route.query || {}
  const displayStageParam = q.displayStage as string
  // 本地乐观更新：先渲染用户消息
  records.value.push({ [label.value]: content })
  scrollToBottom()
  sending.value = true
  try {
    const res = await api.pcdSend({
      name: patient.name,
      patient_id: patient.id,
      text: content,
      // 若当前是在查看指定阶段（例如 T0）的心理咨询记录，则要求后端把新对话也写入该阶段
      stage: displayStageParam || undefined,
    })
    text.value = ''
    if (res.human_review) {
      await loadHistory()
      router.push('/review-wait')
      return
    }
    // 如果返回了助手回复，先行渲染；否则回退到拉取历史
    if (res.assistant_reply) {
      records.value.push({ '小慰': String(res.assistant_reply) })
      scrollToBottom()
    } else {
      await loadHistory()
    }
  } catch (e:any) {
    message.error(e?.response?.data?.detail || '发送失败，请稍后再试')
    // 回滚本地添加的用户消息（避免与历史重复）
    records.value.pop()
  } finally {
    sending.value = false
  }
}

async function onEnd() {
  const res = await api.pcdEnd({ name: patient.name, patient_id: patient.id })
  
  // 若需要制定 to-do-list，显示提示并保持在当前页面
  if (res.next === 'need_todo') {
    // 将提示作为助手消息添加到对话中
    records.value.push({ '小慰': res.prompt || '' })
    scrollToBottom()
    message.info('请先制定下一阶段的 to-do-list 任务')
    return
  }
  
  // 若已制定，显示确认对话框（不自动跳转）
  if (res.next === 'confirm_todo') {
    // 将确认提示添加到对话中
    if (res.confirm_prompt) {
      records.value.push({ '小慰': res.confirm_prompt })
      scrollToBottom()
    }
    // 显示确认对话框
    confirmPrompt.value = res.confirm_prompt || ''
    todoTasks.value = res.todo_tasks || []
    currentStage.value = res.current_stage || ''
    showConfirmModal.value = true
    return
  }
  
  // T4 结束
  if (res.next === 'done') {
    router.push({ path: '/end', query: { message: encodeURIComponent(res.message || '') } })
  }
}

async function onConfirmTodo() {
  try {
    const res = await api.pcdConfirmTodo({ name: patient.name, patient_id: patient.id })
    showConfirmModal.value = false
    
    if (res.next === 'stay') {
      // 显示完成提示
      message.success(res.message || '本环节已完成')
      // 隐藏"结束对话"按钮
      sessionCompleted.value = true
      // 添加后续提示到对话中
      if (res.followup_info) {
        records.value.push({ '小慰': res.followup_info })
        scrollToBottom()
      }
      // 重新加载历史以获取下一环节解锁信息
      await loadHistory()
      // 启动定时检查
      startCheckUnlock()
    }
  } catch (e: any) {
    message.error(e?.response?.data?.detail || '确认失败')
  }
}

function startCheckUnlock() {
  // 防止重复创建定时器
  if (checkUnlockTimer) {
    return
  }
  
  // 如果心理咨询已完成且有下一环节解锁信息，启动定时检查
  if (sessionCompleted.value && nextUnlockInfo.value && !nextUnlockInfo.value.unlocked) {
    console.log('[心理咨询] 启动定时检查器，每5秒检查一次解锁状态')
    checkUnlockTimer = setInterval(async () => {
      try {
        console.log('[心理咨询] 正在检查解锁状态...')
        // 检查是否已解锁（使用实际阶段）
        const res = await api.pcdHistory(patient.name, patient.id)
        const info = res.next_unlock_info
        console.log('[心理咨询] 解锁状态:', info)
        
        // 更新实际阶段
        if (res.current_stage) {
          actualStage.value = res.current_stage
        }
        if (!info || info.unlocked === true) {
          // 已解锁，根据next_module跳转到对应环节
          const nextModule = info?.next_module || 'followup'
          const nextStage = info?.next_stage || 'T1'
          console.log('[心理咨询] 已解锁，下一环节:', nextModule, '阶段:', nextStage)
          clearInterval(checkUnlockTimer)
          checkUnlockTimer = null
          message.success('下一环节已解锁，正在跳转...')
          setTimeout(() => {
            if (nextModule === 'questionnaire') {
              router.replace(`/stage/${nextStage}`)
            } else if (nextModule === 'followup') {
              router.replace('/chat/followup')
            } else if (nextModule === 'consultation') {
              router.replace('/chat/psychological')
            } else {
              // 默认跳转到问卷阶段
              router.replace(`/stage/${nextStage}`)
            }
          }, 1000)
        }
      } catch (e) {
        console.error('[心理咨询] 检查解锁状态失败:', e)
      }
    }, 5000) // 每5秒检查一次
  }
}

function stopCheckUnlock() {
  if (checkUnlockTimer) {
    clearInterval(checkUnlockTimer)
    checkUnlockTimer = null
  }
}

onMounted(() => {
  const q = route.query || {}
  loadHistory()
})

onUnmounted(() => {
  stopCheckUnlock()
})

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

