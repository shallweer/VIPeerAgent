<template>
  <a-card :title="decodeURIComponent($route.params.name as string)" :bordered="false">
    <div v-if="!patient.name || !patient.id" style="margin-bottom: 12px">
      <a-alert type="warning" message="请先登录后再填写问卷" show-icon />
      <a-button type="link" @click="goLogin">前往登录</a-button>
    </div>

    <!-- 指导语：仅在 BSI-53 问卷显示 -->
    <a-typography-paragraph
      v-if="instructionText"
      style="margin-bottom: 12px; white-space: pre-wrap"
    >
      {{ instructionText }}
    </a-typography-paragraph>

    <QuestionnaireForm
      v-else-if="patient.name && patient.id"
      ref="qfRef"
      :questionnaire-name="decodeURIComponent($route.params.name as string)"
      v-model:answers="answers"
      @complete-change="(ok:boolean)=>{complete=ok}"
      @missing-change="(arr:string[])=>{missing=arr}"
    />
    <!-- 由于上方 v-else-if，若 instructionText 存在仍需渲染 Form，这里再单独渲染一次 -->
    <QuestionnaireForm
      v-if="instructionText && patient.name && patient.id"
      ref="qfRef"
      :questionnaire-name="decodeURIComponent($route.params.name as string)"
      v-model:answers="answers"
      @complete-change="(ok:boolean)=>{complete=ok}"
      @missing-change="(arr:string[])=>{missing=arr}"
    />

    <div v-if="patient.name && patient.id" style="margin-top: 12px">
      <a-button type="primary" :disabled="!complete" :loading="loading" @click="onSubmit">提交</a-button>
      <a-typography-text v-if="!complete" type="secondary" style="margin-left:8px">请完成所有题目后再提交</a-typography-text>
    </div>
  </a-card>
</template>

<script setup lang="ts">
import { ref, nextTick, onMounted, computed } from 'vue'
import { useRouter } from 'vue-router'
import QuestionnaireForm from '../widgets/QuestionnaireForm.vue'
import { api } from '../api'
import { usePatientStore } from '../stores/patient'
import { message } from 'ant-design-vue'

const patient = usePatientStore()
const router = useRouter()
const answers = ref<Record<string, string>>({})
const loading = ref(false)
// 完整性与缺失题号
const complete = ref(false)
const missing = ref<string[]>([])

// =============== 新增：根据问卷名称与阶段生成指导语 ===============
const questionnaireName = computed(() => decodeURIComponent((router.currentRoute.value.params.name as string) || ''))
const stageParam = computed(() => (router.currentRoute.value.query.stage as string) || 'T0')
const instructionText = computed(() => {
  // 仅针对 BSI-53
  if (questionnaireName.value === 'BSI-53' || questionnaireName.value.includes('BSI')) {
    return stageParam.value === 'T0'
      ? '请根据您最近半年来的实际情况，完成此问卷。'
      : '请根据您最近一周的心理状况完成以下问卷。'
  }
  return ''
})
// ================================================================

function goLogin() {
  router.push('/login')
}

// 刷新安全：若该问卷不在“缺失列表”，说明已完成 → 立即重定向回阶段列表，避免重复填写
onMounted(async () => {
  if (!patient.name || !patient.id) return
  const qName = questionnaireName.value
  const stage = stageParam.value
  try {
    let miss: string[] = []
    if (stage === 'T0') {
      const res = await api.listT0Missing(patient.name, patient.id)
      miss = res?.missing || []
    } else {
      const res = await api.listMissing(patient.name, patient.id, stage)
      miss = res?.missing || []
    }
    if (!miss.includes(qName)) {
      // 已完成：提示并跳回阶段列表
      message.info('该问卷已完成，无需重复填写')
      const target = stage === 'T0' ? '/t0' : `/stage/${stage}`
      await router.replace({ path: target, query: { _t: Date.now().toString() } })
    }
  } catch { /* 忽略：网络波动时仍允许填写 */ }
})

async function onSubmit() {
  if (!patient.name || !patient.id) return
  if (!complete.value) {
    message.warning('请完成所有题目后再提交')
    return
  }
  loading.value = true
  try {
    const stage = stageParam.value
    const res = await api.submitQuestionnaire({
      name: patient.name,
      patient_id: patient.id,
      stage,
      questionnaire: questionnaireName.value,
      answers: answers.value,
    })
    // 新增：若是 T1~T4 的 BSI-53 且总分>=63，后端会返回 next='referral'，前端立即跳转至专业转诊
    if (res && res.next === 'referral') {
      await router.replace({ path: '/chat/referral', query: { _t: Date.now().toString() } })
      return
    }
    const savedStage = (res && res.saved_stage) || stage
    const target = savedStage === 'T0' ? '/t0' : `/stage/${savedStage}`
    const current = router.currentRoute.value.fullPath
    const to = { path: target, query: { _t: Date.now().toString() } }
    if (current.startsWith(target)) {
      await router.replace(to)
    } else {
      await router.replace(target)
    }
  } catch (e:any) {
    const detail = e?.response?.data?.detail || '提交失败，请稍后重试'
    message.error(detail)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped></style>
