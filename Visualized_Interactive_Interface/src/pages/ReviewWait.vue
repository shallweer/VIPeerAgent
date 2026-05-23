<template>
  <a-card title="人工审核" :bordered="false" style="max-width: 800px; margin: 0 auto">
    <a-result status="warning" title="人工审核中">
      <template #subTitle>
        听到您说的这些内容，我非常担心您现在的状态。我能感受到您在面临巨大的痛苦。您目前是否处于一个相对安全的环境？为了您的安全，我将连接我们的专业心理支持团队。请耐心等待，晚一点他们将与您联系，进一步为您相应的支持。
      </template>
      <!-- 按需求：患者端不提供返回按钮，停留在该页面等待管理员解除 -->
    </a-result>
    <div style="margin-top: 16px; text-align: center; color: #999; font-size: 12px;">
      正在等待审核...（每4秒检查一次）
    </div>
  </a-card>
</template>

<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { usePatientStore } from '../stores/patient'

// 患者端：不提供返回按钮，轮询后端状态；当管理员解除后按后端回退逻辑跳转
const router = useRouter()
const patient = usePatientStore()
let timer: any = null
const pollCount = ref(0)

/**
 * 根据后端返回的 next 值跳转到对应页面
 * 回退逻辑（与 Progress_Callback.plan_next_after_human_review 保持一致）：
 * 
 * 允许继续使用智能体时：
 * - 情况 A（来自高风险筛查/嵌入式问答）：source='embedded' → next='psychological'（进入心理咨询）
 * - 情况 B（来自心理咨询）：source='counseling' → next='psychological'（继续心理咨询）
 * - 情况 C（来自加强随访）：source='follow_up' → next='followup'（继续随访）
 * - 情况 D（来自专业转诊）：source='referral' → next='referral'（继续转诊）
 * 
 * 不允许继续时：
 * - next='referral'（进入专业转诊）
 */
function go(next: string | undefined, returnDisplayStage?: string) {
  if (!next) return
  if (next === 'psychological') {
    if (returnDisplayStage) {
      router.replace({ path: '/chat/psychological', query: { displayStage: String(returnDisplayStage) } })
    } else {
      router.replace('/chat/psychological')
    }
  } else if (next === 'followup') {
    router.replace('/chat/followup')
  } else if (next === 'referral') {
    router.replace('/chat/referral')
  }
}

/**
 * 轮询后端审核状态
 * 当 status === 'resolved' 时，根据 next 字段跳转到对应页面
 */
async function poll() {
  try {
    const res = await api.reviewStatus(patient.name, patient.id)
    if (res && res.status === 'resolved') {
      // 审核已完成，清除定时器并跳转
      if (timer) {
        clearInterval(timer)
        timer = null
      }
      // 根据后端规划的 next 值跳转；若为心理咨询则带上触发人审时的显示阶段
      go(res.next, res.return_display_stage)
    }
  } catch (err) {
    // 网络错误或其他异常，继续轮询
    console.error('轮询审核状态失败:', err)
  }
}

onMounted(() => {
  // 进入页面就立即检查一次
  poll()
  // 然后每4秒轮询一次
  timer = setInterval(() => {
    pollCount.value++
    poll()
  }, 4000)
})

onBeforeUnmount(() => {
  if (timer) {
    clearInterval(timer)
    timer = null
  }
})
</script>

