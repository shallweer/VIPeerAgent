<template>
  <a-card title="登录" :bordered="false" style="max-width: 520px; margin: 0 auto">
    <a-form layout="vertical" :model="form" :rules="rules" @finish="onSubmit">
      <a-form-item label="昵称" name="name">
        <a-input v-model:value="form.name" placeholder="请输入昵称" />
      </a-form-item>
      <a-form-item label="唯一编号" name="id">
        <a-input v-model:value="form.id" placeholder="请输入唯一编号" />
      </a-form-item>
      <a-form-item>
        <div style="display:flex;gap:8px;align-items:center;">
          <a-button type="primary" html-type="submit" :loading="loading">登录</a-button>
          <router-link class="btn" to="/signup">返回报名页</router-link>
        </div>
      </a-form-item>
    </a-form>
  </a-card>
</template>

<script setup lang="ts">
import { reactive, ref, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { message } from 'ant-design-vue'
import { usePatientStore } from '../stores/patient'
import { api } from '../api'

const form = reactive({ name: '', id: '' })
const rules = {
  name: [{ required: true, message: '请输入昵称', trigger: ['blur', 'change'] }],
  id: [{ required: true, message: '请输入唯一编号', trigger: ['blur', 'change'] }],
}

const loading = ref(false)
const router = useRouter()
const route = useRoute()
const patient = usePatientStore()

onMounted(() => {
  const qName = (route.query.name as string) || ''
  const qId = (route.query.id as string) || ''
  if (qName) form.name = qName
  if (qId) form.id = qId
})

async function onSubmit() {
  loading.value = true
  try {
    const res = await api.login({ name: form.name.trim(), patient_id: form.id.trim() })
    // 使用后端返回的归一化姓名与编号，避免因空格/大小写/清洗造成的不一致
    patient.login(res.name || form.name, (res.patient_id || form.id), res.status || 'ongoing', res.finish_reason || '')

    // 若该患者整体流程已结束，则直接进入结束页，不再继续断点续做
    if (res.status === 'finished') {
      const msg = res.finish_reason === 'referral'
        ? '本次评估结果显示，您当前的心理困扰程度较高，我们已经为您推荐了专业的线下机构或热线资源。后续如有需要，建议优先联系专业机构获得进一步帮助。\n\n感谢您配合本次评估，祝您早日好转。'
        : undefined
      // 若为“专业转诊”结束，进入转诊专用结束页；否则进入通用结束页
      if (res.finish_reason === 'referral') {
        router.push('/end-referral')
      } else {
        router.push({
          path: '/end',
          query: msg ? { message: encodeURIComponent(msg) } : {}
        })
      }
      return
    }

    const p = await api.progress(patient.name, patient.id)
    patient.setProgress(p)
    // 断点续做：根据后端返回的最近流程跳转
    const lf = await api.lastFlow(patient.name, patient.id)
    switch (lf.next) {
      case 'review-wait':
        router.push('/review-wait');
        break
      case 't0':
        router.push('/t0');
        break
      case 'questionnaire':
        if (lf.questionnaire && lf.stage) {
          router.push(`/questionnaire/${encodeURIComponent(lf.questionnaire)}?stage=${encodeURIComponent(lf.stage)}`)
        } else {
          router.push('/t0')
        }
        break
      case 'stage':
        router.push(`/stage/${encodeURIComponent(lf.stage || p.current_stage || 'T1')}`)
        break
      case 'psychological':
        if (lf.display_stage) {
          router.push({
            path: '/chat/psychological',
            query: { displayStage: String(lf.display_stage || '') }
          })
        } else {
          router.push('/chat/psychological')
        }
        break
      case 'followup':
        router.push('/chat/followup')
        break
      case 'qa':
        router.push('/chat/qa')
        break
      case 'referral':
        router.push('/chat/referral')
        break
      case 'article_push': {
        const pld = lf.payload || {}
        // 通过 query 把必要的显示参数带回推送页；内容由后端payload恢复为准
        router.push({
          path: '/followup-push',
          query: {
            next: 'psychological',
            displayStage: String(pld.display_stage || ''),
            hideEndButton: (pld.hide_end_button ? '1' : '0'),
          }
        })
        break
      }
      case 'wait':
        // 不再使用等待页：未解锁时统一回到心理咨询，允许继续对话
        router.push('/chat/psychological')
        break
      default:
        router.push('/t0')
    }
  } catch (e: any) {
    const detail = e?.response?.data?.detail || '输入的姓名或唯一编号可能有误，请重新输入'
    message.error(detail)
  } finally {
    loading.value = false
  }
}
</script>

