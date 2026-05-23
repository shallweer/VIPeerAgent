<template>
  <a-card :title="title" :bordered="false">
    <a-typography-paragraph style="margin-bottom:16px">
      请按照您最近一周的心理状况进行填写。
    </a-typography-paragraph>
    <div v-if="loading" style="text-align:center; padding: 48px 0">
      <a-spin />
    </div>
    <div v-else>
      <a-list :data-source="missing" bordered>
        <template #renderItem="{ item }">
          <a-list-item>
            <div style="display:flex;align-items:center;justify-content:space-between;width:100%">
              <div>{{ item }}</div>
              <a-button type="link" @click="goFill(item)">去填写</a-button>
            </div>
          </a-list-item>
        </template>
      </a-list>

      <div v-if="missing.length === 0" style="margin-top:12px; display:flex; justify-content:flex-end">
        <a-button type="primary" :loading="submitting" @click="onComplete">完成本阶段并进入下一步</a-button>
      </div>
    </div>
  </a-card>
</template>

<script setup lang="ts">
import { onMounted, ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import { usePatientStore } from '../stores/patient'

const route = useRoute()
const router = useRouter()
const patient = usePatientStore()

const stage = computed(() => (route.params.stage as string) || 'T1')
const title = computed(() => `${stage.value} 阶段 - 待完成问卷`)

const loading = ref(false)
const submitting = ref(false)
const missing = ref<string[]>([])

function goFill(name: string) {
  router.push(`/questionnaire/${encodeURIComponent(name)}?stage=${stage.value}`)
}

async function fetchMissing() {
  loading.value = true
  try {
    const res = await api.listMissing(patient.name, patient.id, stage.value)
    missing.value = res.missing || []
  } finally {
    loading.value = false
  }
}

async function onComplete() {
  submitting.value = true
  try {
    const res = await api.completeStage(patient.name, patient.id, stage.value)
    if (res.bsi_total !== undefined) {
      // 根据 next 进行跳转（使用 replace + 唯一 query，避免导航到相同路由被忽略导致“卡住”）
      const stamp = Date.now().toString()
      if (res.next === 'referral') {
        await router.replace({ path: '/chat/referral', query: { _t: stamp } })
        return
      }
      if (res.next === 'done') {
        await router.replace({ path: '/end', query: { _t: stamp, message: encodeURIComponent(res.message || '') } })
        return
      }
      if (res.next === 'psychological') {
        await router.replace({ path: '/chat/psychological', query: { _t: stamp } })
      } else if (res.next === 'qa') {
        await router.replace({ path: '/chat/qa', query: { _t: stamp } })
      } else if (res.next === 'followup') {
        await router.replace({ path: '/chat/followup', query: { _t: stamp } })
      } else if (res.next === 'stage' && res.stage) {
        await router.replace({ path: `/stage/${res.stage}`, query: { _t: stamp } })
      }
    }
  } finally {
    submitting.value = false
  }
}

onMounted(fetchMissing)
</script>

