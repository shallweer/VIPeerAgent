<template>
  <a-card title="T0 阶段 - 待完成问卷" :bordered="false">
    <a-typography-paragraph style="margin-bottom:16px">
      在开始正式对话之前，还需要您按照最近半年的感受填写几个问卷，了解您目前的真实感受。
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

      <div v-if="missing.length === 0" style="margin-top:16px">
        <a-alert type="success" show-icon message="您已完成 T0 阶段剩余问卷" />
        <div style="margin-top:12px; display:flex; justify-content:flex-end">
          <a-button type="primary" :loading="submitting" @click="onCompleteT0">完成T0并进入下一步</a-button>
        </div>
      </div>
    </div>
  </a-card>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { usePatientStore } from '../stores/patient'
import { api } from '../api'

const router = useRouter()
const patient = usePatientStore()
const loading = ref(false)
const submitting = ref(false)
const missing = ref<string[]>([])

function goFill(name: string) {
  router.push(`/questionnaire/${encodeURIComponent(name)}?stage=T0`)
}

async function fetchMissing() {
  loading.value = true
  try {
    const res = await api.listT0Missing(patient.name, patient.id)
    missing.value = res.missing || []
  } finally {
    loading.value = false
  }
}

async function onCompleteT0() {
  submitting.value = true
  try {
    const res = await api.completeT0(patient.name, patient.id)
    if (res.risk_group) patient.setRiskGroup(res.risk_group)
    // 根据 next 跳转（使用 replace + 唯一 query，避免导航到相同路由被忽略导致“卡住”）
    const stamp = Date.now().toString()
    if (res.next === 'psychological') {
      await router.replace({ path: '/chat/psychological', query: { _t: stamp } })
    } else if (res.next === 'qa') {
      await router.replace({ path: '/chat/qa', query: { _t: stamp } })
    } else if (res.next === 'referral') {
      await router.replace({ path: '/chat/referral', query: { _t: stamp } })
    } else {
      await router.replace({ path: '/chat/psychological', query: { _t: stamp } })
    }
  } finally {
    submitting.value = false
  }
}

onMounted(fetchMissing)
</script>

