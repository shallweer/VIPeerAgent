<template>
  <a-card title="报名参与研究" :bordered="false" class="enroll-page-card">
    <section class="enroll-hero">
      <div class="enroll-hero-title">请先完成报名与信息核对</div>
      <div class="enroll-hero-subtitle">如果您已报名、忘记编号或需要管理员入口，可直接点击下方卡片跳转</div>
    </section>

    <section class="enroll-quick-cards">
      <button type="button" class="quick-card primary-card" @click="goLogin">
        <div class="quick-card-badge">登录入口</div>
        <div class="quick-card-title">如果您已经报名成功，请点击此进入登陆界面</div>
        <div class="quick-card-subtitle">点击进入登录页面</div>
      </button>

      <button type="button" class="quick-card secondary-card" @click="openRetrieve">
        <div class="quick-card-badge">编号查询</div>
        <div class="quick-card-title">如果您忘记了专属编号，请点击此查询编号</div>
        <div class="quick-card-subtitle">点击查询您的编号</div>
      </button>

      <button type="button" class="quick-card admin-card" @click="router.push('/admin/login')">
        <div class="quick-card-badge">管理入口</div>
        <div class="quick-card-title">管理员入口：管理员登录</div>
        <div class="quick-card-subtitle">进入管理员后台</div>
      </button>
    </section>

    <a-typography-paragraph class="enroll-copy">
      嗨，欢迎访问心理健康同伴咨询智能体，我是你的同伴咨询导师“小慰”。在这里，你可以安全、自由地与我聊天，倾诉你近期经历的压力事件。在开始我们的对话之前，有一个重要的提醒哦：请你牢记在报名时填写的<strong>姓名</strong>和<strong>专属编号</strong>。这是你后续登录时的用户名和密码。如果忘记编号，可以通过手机号进行找回。
    </a-typography-paragraph>

    <a-typography-paragraph class="enroll-copy">
      请先完成以下两份表单：基本信息表 与 BSI-53（53 项简明症状评估量表）。
    </a-typography-paragraph>

    <div class="enroll-form-shell">
      <a-tabs v-model:activeKey="active" class="enroll-tabs">
        <a-tab-pane key="basic" tab="基本信息表">
          <QuestionnaireForm
            :questionnaire-name="basicName"
            v-model:answers="basicAnswers"
            @complete-change="(ok:boolean)=>{completeBasic=ok}"
            @missing-change="(arr:string[])=>{missingBasic=arr}"
          />
        </a-tab-pane>
        <a-tab-pane key="bsi" tab="BSI-53">
          <QuestionnaireForm
            :questionnaire-name="bsiName"
            v-model:answers="bsiAnswers"
            @complete-change="(ok:boolean)=>{completeBSI=ok}"
            @missing-change="(arr:string[])=>{missingBSI=arr}"
          />
        </a-tab-pane>
      </a-tabs>

      <div class="enroll-actions">
        <a-button type="primary" size="large" :loading="loading" @click="onSubmit">提交报名</a-button>
      </div>
    </div>

    <a-divider class="enroll-divider" />

    <div v-if="decision">
      <template v-if="decision === 'gte63'">
        <a-alert type="warning" show-icon>
          <template #message>亲爱的参与者，您好！</template>
          <template #description>
            <div>首先，请允许我们再次向您表达最诚挚的谢意。感谢您抽出宝贵时间参与我们的研究评估，并真诚地分享您的情况。您的这份信任与贡献，对我们至关重要。</div>
            <div style="margin-top:8px">根据研究方案设定的标准，我们需要对所有参与者的初步评估结果进行审慎分析。我们非常认真地阅读了您的资料，经过综合评估，您的回答情况与本次我们研究的主题匹配度不高。很抱歉，我们无法将您纳入本次的研究。</div>
            <div style="margin-top:8px">再次衷心感谢您对本项目的无私支持。</div>
          </template>
        </a-alert>
      </template>
      <template v-else>
        <a-alert type="success" show-icon>
          <template #message>亲爱的小伙伴，您好！</template>
          <template #description>
            <div>非常感谢您对本项目的关注与信任，并认真完成了前期评估。您将与我们的心理健康同伴咨询智能体“小慰”一起开启为期四周的、温暖的心灵抚慰之旅。</div>
            <div v-if="assignedId" style="margin-top:8px;font-weight:600">您的编号是：{{ assignedId }}</div>
            <div v-if="assignedId" style="margin-top:4px;">请保存好您的编号以用于后续登录</div>
            <div style="margin-top:8px"><a-button type="primary" @click="goLogin">前往登录</a-button></div>
          </template>
        </a-alert>
      </template>
    </div>
  </a-card>

  <a-modal v-model:open="retrieveVisible" title="查询专属编号" :footer="null" @afterOpen="() => { retrieveError=''; retrieveResult=null }">
    <div v-if="!retrieveResult">
      <a-form layout="vertical">
        <a-form-item label="预留手机号">
          <a-input v-model:value="retrievePhone" placeholder="请输入报名时填写的手机号" />
        </a-form-item>
        <a-form-item>
          <a-button type="primary" :loading="retrieving" @click="onRetrieve">查询编号</a-button>
        </a-form-item>
      </a-form>
      <a-typography-text type="danger" v-if="retrieveError">{{ retrieveError }}</a-typography-text>
    </div>
    <div v-else>
      <a-result status="success" title="查询成功">
        <template #subTitle>
          <div>姓名：{{ retrieveResult.name }}</div>
          <div style="margin-top:4px">唯一编号：<a-typography-text copyable>{{ retrieveResult.patient_id }}</a-typography-text></div>
        </template>
        <template #extra>
          <a-button type="primary" @click="goLoginPrefilled">去登录并自动填充</a-button>
        </template>
      </a-result>
    </div>
  </a-modal>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import QuestionnaireForm from '../widgets/QuestionnaireForm.vue'
import { api } from '../api'
import { message } from 'ant-design-vue'

const router = useRouter()
const basicName = '基本信息表'
const bsiName = 'BSI-53(53 项简明症状评估量表)'
const active = ref('basic')
const basicAnswers = ref<Record<string, string>>({})
const bsiAnswers = ref<Record<string, string>>({})
const loading = ref(false)
const decision = ref<'gte63' | 'lt63' | ''>('')
const assignedId = ref('')
const completeBasic = ref(false)
const completeBSI = ref(false)
const missingBasic = ref<string[]>([])
const missingBSI = ref<string[]>([])
const retrieveVisible = ref(false)
const retrievePhone = ref('')
const retrieving = ref(false)
const retrieveError = ref('')
const retrieveResult = ref<{ name: string; patient_id: string } | null>(null)

function openRetrieve() {
  retrieveVisible.value = true
  retrievePhone.value = ''
  retrieveError.value = ''
  retrieveResult.value = null
}

function goLogin() {
  router.push('/login')
}

function goLoginPrefilled() {
  if (retrieveResult.value) {
    router.push({ path: '/login', query: { name: retrieveResult.value.name, id: retrieveResult.value.patient_id } })
  } else {
    router.push('/login')
  }
}

async function onRetrieve() {
  retrieveError.value = ''
  const phone = (retrievePhone.value || '').trim()
  if (!phone) {
    retrieveError.value = '请输入手机号'
    return
  }
  retrieving.value = true
  try {
    const res = await api.retrieveId(phone)
    retrieveResult.value = { name: res.name, patient_id: res.patient_id }
  } catch (e: any) {
    const detail = e?.response?.data?.detail || '查询失败，请稍后再试'
    retrieveError.value = detail
  } finally {
    retrieving.value = false
  }
}

async function onSubmit() {
  if (!completeBasic.value || !completeBSI.value) {
    const parts: string[] = []
    if (!completeBasic.value) parts.push(`基本信息表缺少题目：${missingBasic.value.slice(0,5).join('、')}${missingBasic.value.length>5?' 等':''}`)
    if (!completeBSI.value) parts.push(`BSI-53 缺少题目：${missingBSI.value.slice(0,5).join('、')}${missingBSI.value.length>5?' 等':''}`)
    message.warning(parts.join('；') || '请完成所有题目后再提交')
    return
  }
  loading.value = true
  try {
    const preview = await api.enrollPreview({
      name: '报名阶段',
      basic_answers: basicAnswers.value,
      bsi_answers: bsiAnswers.value,
    })
    decision.value = preview.decision
    if (preview.decision === 'lt63') {
      const commit = await api.enrollCommit({
        name: basicAnswers.value['1'] || '未命名',
        basic_answers: basicAnswers.value,
        bsi_answers: bsiAnswers.value,
      })
      assignedId.value = commit.patient_id
    }
  } catch (e: any) {
    decision.value = ''
    const detail = e?.response?.data?.detail || '提交失败，请检查必填项是否已填写完整'
    message.error(detail)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.enroll-page-card {
  max-width: 980px;
  margin: 0 auto;
  border-radius: 20px;
  overflow: hidden;
  box-shadow: 0 14px 40px rgba(15, 23, 42, 0.08);
}

.enroll-hero {
  padding: 6px 2px 18px;
}

.enroll-hero-title {
  font-size: 20px;
  font-weight: 800;
  color: #0f172a;
  margin-bottom: 6px;
}

.enroll-hero-subtitle {
  font-size: 14px;
  color: #64748b;
  line-height: 1.7;
}

.enroll-quick-cards {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin: 8px 0 22px;
}

.quick-card {
  text-align: left;
  border: 1px solid #e2e8f0;
  background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
  border-radius: 18px;
  padding: 18px 18px 16px;
  box-shadow: 0 10px 24px rgba(15, 23, 42, 0.06);
  cursor: pointer;
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}

.quick-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 14px 30px rgba(15, 23, 42, 0.12);
  border-color: #cbd5e1;
}

.quick-card:focus-visible {
  outline: 3px solid rgba(37, 99, 235, 0.25);
  outline-offset: 2px;
}

.quick-card-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 5px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 800;
  margin-bottom: 12px;
  letter-spacing: 0.06em;
}

.quick-card-title {
  font-size: 17px;
  font-weight: 800;
  color: #0f172a;
  line-height: 1.55;
}

.quick-card-subtitle {
  margin-top: 8px;
  font-size: 14px;
  color: #475569;
  font-weight: 600;
}

.primary-card {
  border-left: 6px solid #2563eb;
}

.primary-card .quick-card-badge {
  color: #1d4ed8;
  background: rgba(37, 99, 235, 0.10);
}

.secondary-card {
  border-left: 6px solid #8b5cf6;
}

.secondary-card .quick-card-badge {
  color: #7c3aed;
  background: rgba(139, 92, 246, 0.10);
}

.admin-card {
  border-left: 6px solid #f59e0b;
}

.admin-card .quick-card-badge {
  color: #d97706;
  background: rgba(245, 158, 11, 0.12);
}

.enroll-copy {
  color: #334155;
  line-height: 1.85;
  margin-bottom: 12px;
}

.enroll-form-shell {
  padding: 18px;
  border-radius: 18px;
  background: #f8fafc;
  border: 1px solid #e2e8f0;
}

.enroll-tabs :deep(.ant-tabs-nav) {
  margin-bottom: 16px;
}

.enroll-actions {
  display: flex;
  justify-content: flex-start;
  margin-top: 18px;
}

.enroll-divider {
  margin: 22px 0;
}

@media (max-width: 900px) {
  .enroll-quick-cards {
    grid-template-columns: 1fr;
  }

  .quick-card-title {
    font-size: 16px;
  }
}
</style>
