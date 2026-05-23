<template>
  <a-card :bordered="false" style="max-width: 900px; margin: 0 auto">

    <div v-if="displayPushText" class="push-text" v-html="displayPushText" />
    <a-alert v-else type="info" show-icon message="暂无推送内容" />

    <a-typography-paragraph style="margin-top: 24px;">
      另外此次对话之后的4天，我们需要对您的情况进行评估，以便更好的了解您目前的情况。您记得再次登录账号，找我哦。当然，在这期间，您可以随时找我聊天，我会一直在这里陪伴你!
    </a-typography-paragraph>

    <div style="display:flex; justify-content:flex-end; margin-top: 16px">
      <a-button type="primary" @click="goNext">好的，我知道了</a-button>
    </div>
  </a-card>
</template>

<script setup lang="ts">
import { onMounted, computed } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { useFollowupStore } from '../stores/followup'
import { storeToRefs } from 'pinia'
import { api } from '../api'
import { usePatientStore } from '../stores/patient'

const router = useRouter()
const route = useRoute()
const patient = usePatientStore()
const follow = useFollowupStore()
const { pushText, urls, nextStage } = storeToRefs(follow)

// 仅显示开场白：过滤掉以“ - 查看链接”开头的行
const displayPushText = computed(() => {
  const t = pushText.value || ''
  if (!t) return ''
  
  // 将 Markdown 链接 [标题](URL) 转换为 HTML <a> 标签，标题加粗加大
  const lines = t.split(/\r?\n/).map(line => {
    // 匹配 Markdown 链接格式: [标题](URL)
    const mdLinkRegex = /\[([^\]]+)\]\(([^)]+)\)/g
    return line.replace(mdLinkRegex, '<a href="$2" target="_blank" rel="noopener noreferrer" style="color:#1890ff;text-decoration:underline;font-size:18px;font-weight:600;">$1</a>')
  })
  
  return lines.join('<br>')
})

onMounted(async () => {
  // 进入推送页时：通知后端记录 last_flow=article_push，并尝试从后端恢复payload（用于“退出再登录”原样恢复）
  try {
    if (patient.name && patient.id) {
      await api.articlePushEnter(patient.name, patient.id)
      const pr = await api.articlePushPayload(patient.name, patient.id)
      const pld = (pr && pr.payload) ? pr.payload : {}
      const text = String(pld.push_text || '')
      const stage = String(pld.display_stage || '')
      const u = Array.isArray(pld.urls) ? pld.urls : []
      if (text || u.length) {
        follow.setPush(text, stage, u)
      }
    }
  } catch (e) {
    console.error('[推送页面] 后端payload恢复失败：', e)
  }

  // 兜底：若从旧版本页面带 query 进入，则同步一次到 store
  const q = route.query || {}
  const qText = (q.pushText as string) || ''
  const qStage = (q.nextStage as string) || ''
  const qUrls = (() => {
    try { return JSON.parse((q.urls as string) || '[]') } catch { return [] }
  })()

  if (!pushText.value && (qText || qUrls.length)) {
    follow.setPush(qText, qStage, qUrls)
  }
})

async function goNext() {
  // 通知后端：用户已确认离开推送页（清空 last_flow 和 payload）
  try {
    if (patient.name && patient.id) {
      await api.articlePushLeave(patient.name, patient.id, 'ack')
    }
  } catch (e) {
    console.error('[推送页面] 离开推送页时清理后端状态失败：', e)
  }

  const q = route.query || {}
  // 新流程：如果 query 中指定了 next，则跳转到对应页面
  if (q.next === 'psychological') {
    const displayStage = q.displayStage as string
    const hideEndButton = q.hideEndButton as string
    
    console.log(`[推送页面] 跳转回心理咨询，显示阶段: ${displayStage}，隐藏结束按钮: ${hideEndButton}`)
    
    follow.reset()
    // 跳转时携带displayStage和hideEndButton参数
    router.push({
      path: '/chat/psychological',
      query: {
        displayStage: displayStage || '',
        hideEndButton: hideEndButton || '0'
      }
    })
    return
  }
  // 旧流程：跳转到下一阶段问卷列表
  const stage = nextStage.value || 'T1'
  follow.reset()
  router.push(`/stage/${stage}`)
}
</script>

<style scoped>
.push-text {
  /* 保留原来的换行，同时允许在长连续字符串中断行 */
  white-space: pre-wrap;
  word-break: break-word;
  overflow-wrap: anywhere;
}
.link-list {
  /* 使用 inside 让项目符号出现在文本前，避免折行导致的错位 */
  list-style-position: inside;
  list-style-type: disc;
  padding-left: 0; /* inside 时去除默认缩进 */
  margin: 0;
}
.link-list li {
  margin-bottom: 6px;
  /* li 自身也允许断行，避免超长 URL 撑出容器 */
  word-break: break-word;
  overflow-wrap: anywhere;
}
.link-item {
  display: inline; /* 使用 inline 确保项目符号紧跟在链接文本前 */
  max-width: 100%;
  /* 关键：超长连续 URL 的断行策略 */
  word-break: break-all;
  overflow-wrap: anywhere;
  white-space: normal; /* 链接文本正常换行 */
}
</style>
