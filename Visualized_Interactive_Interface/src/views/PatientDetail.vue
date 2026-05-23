<template>
  <div class="container" v-if="info">
    <div class="card">
      <div class="row">
        <div class="col">
          <div><strong>患者：</strong>{{ label }}</div>
          <div><strong>阶段：</strong>{{ info.current_stage }}</div>
        </div>
        <div class="col">
          <div><strong>风险组：</strong>{{ info.risk_group || '-' }}</div>
          <div><strong>最近阶段时间：</strong>{{ lastTime(info.history) }}</div>
        </div>
      </div>
    </div>

    <div class="tabbar">
      <div class="tab" :class="{active: tab==='questionnaires'}" @click="tab='questionnaires'">问卷</div>
      <div class="tab" :class="{active: tab==='counseling'}" @click="tab='counseling'">心理咨询</div>
      <div class="tab" :class="{active: tab==='followup'}" @click="tab='followup'">加强随访</div>
      <div class="tab" :class="{active: tab==='embedded'}" @click="tab='embedded'">嵌入式问答</div>
      <div class="tab" :class="{active: tab==='referral'}" @click="tab='referral'">专业转诊</div>
      <div class="tab" :class="{active: tab==='profile'}" @click="tab='profile'">档案</div>
      <div class="tab" :class="{active: tab==='risk'}" @click="tab='risk'">风险识别</div>
      <div class="tab" :class="{active: tab==='progress'}" @click="tab='progress'">进度</div>
    </div>

    <!-- 问卷 -->
    <div v-if="tab==='questionnaires'">
      <div class="card">
        <h3 style="margin:0 0 8px 0;font-size:18px;">各阶段问卷</h3>
        <div v-for="s in stages" :key="s" style="margin-bottom:12px;">
          <div style="font-weight:600;">{{ s }}阶段</div>
          <table class="table" v-if="questionnaires[s] && questionnaires[s].length>0">
            <thead><tr><th>问卷</th><th>文件</th><th>更新时间</th><th>操作</th></tr></thead>
            <tbody>
              <tr v-for="it in questionnaires[s]" :key="it.file">
                <td>{{ it.questionnaire }}</td>
                <td class="muted">{{ it.file }}</td>
                <td>{{ it.mtime }}</td>
                <td>
                  <button class="btn" @click="openQuestionnaire(s, it.questionnaire)">查看</button>
                  <button class="btn" @click="openScore(s, it.questionnaire)">查看得分</button>
                </td>
              </tr>
            </tbody>
          </table>
          <div v-else class="muted">暂无</div>
        </div>
      </div>
      <div class="card" v-if="qRows">
        <div style="display:flex;align-items:center;justify-content:space-between;">
          <h3 style="margin:0;font-size:16px;">问卷详情 - {{ currentQ?.stage }} / {{ currentQ?.qBase }}</h3>
          <button class="btn" @click="qRows=null">关闭</button>
        </div>
        <QuestionnaireTable :rows="qRows||[]" />
      </div>
      <div class="card" v-if="scoreObj">
        <div style="display:flex;align-items:center;justify-content:space-between;">
          <h3 style="margin:0;font-size:16px;">得分结果 - {{ currentQ?.stage }} / {{ currentQ?.qBase }}</h3>
          <button class="btn" @click="scoreObj=null">关闭</button>
        </div>
        <div v-for="(rows, sheet) in scoreObj" :key="sheet" style="margin-top:8px;">
          <div class="muted">{{ sheet }}</div>
          <QuestionnaireTable :rows="rows as any[]" />
        </div>
      </div>
    </div>

    <!-- 心理咨询 -->
    <div v-if="tab==='counseling'">
      <div class="card">
        <div style="display:flex;align-items:center;gap:8px;">
          <label>阶段</label>
          <select class="input" v-model="dlgStage">
            <option v-for="s in dlgStagesCounseling" :key="s" :value="s">{{ s }}</option>
          </select>
          <button class="btn" @click="loadCounseling">加载</button>
        </div>
      </div>
      <div class="card">
        <DialogueTimeline :records="counseling.records" :patientLabel="label" />
      </div>
    </div>

    <!-- 加强随访 -->
    <div v-if="tab==='followup'">
      <div class="card">
        <div style="display:flex;align-items:center;gap:8px;">
          <label>阶段</label>
          <select class="input" v-model="fuStage">
            <option v-for="s in dlgStagesFollowup" :key="s" :value="s">{{ s }}</option>
          </select>
          <button class="btn" @click="loadFollowup">加载</button>
        </div>
      </div>
      <div class="card">
        <DialogueTimeline :records="followup.records" :patientLabel="label" />
      </div>
    </div>

    <!-- 嵌入式问答 -->
    <div v-if="tab==='embedded'">
      <div class="card">
        <div style="display:flex;align-items:center;gap:8px;">
          <label>阶段</label>
          <select class="input" v-model="embeddedStage">
            <option v-for="s in dlgStagesEmbedded" :key="s" :value="s">{{ s }}</option>
          </select>
          <button class="btn" @click="loadEmbedded">加载</button>
        </div>
      </div>
      <div class="card">
        <h4 style="margin-top:0">嵌入式问答 对话记录</h4>
        <DialogueTimeline :records="embedded.records" :patientLabel="label" />
      </div>
      <div class="card">
        <h4 style="margin-top:0">判定日志</h4>
        <pre style="white-space:pre-wrap;">{{ JSON.stringify(embedded.results, null, 2) }}</pre>
      </div>
    </div>

    <!-- 专业转诊 -->
    <div v-if="tab==='referral'">
      <div class="card">
        <h3 style="margin:0 0 8px 0;font-size:18px;">专业转诊记录</h3>
        <pre style="white-space:pre-wrap;">{{ JSON.stringify(referral.records, null, 2) }}</pre>
      </div>
    </div>

    <!-- 风险识别 -->
    <div v-if="tab==='risk'">
      <div class="card" v-if="risk">
        <h3 style="margin:0 0 8px 0;font-size:18px;">风险识别（Patient_Risk_Identification/{{ label }}.json）</h3>
        <div style="display:flex;flex-wrap:wrap;gap:16px;">
          <div><strong>判定阈值：</strong>{{ risk.threshold }}</div>
          <div><strong>风险组：</strong>{{ risk.risk_group || '-' }}</div>
          <div><strong>概率：</strong>{{ typeof risk.probability==='number' ? risk.probability.toFixed(4) : '-' }}</div>
          <div><strong>时间：</strong>{{ risk.ts || '-' }}</div>
        </div>
      </div>
      <div class="card" v-if="risk">
        <h4 style="margin-top:0">计算过程</h4>
        <pre style="white-space:pre-wrap;">{{ risk.content }}</pre>
      </div>
      <div class="card" v-if="risk">
        <h4 style="margin-top:0">特征值与题目明细</h4>
        <div class="muted">features</div>
        <pre style="white-space:pre-wrap;">{{ JSON.stringify(risk.features, null, 2) }}</pre>
        <div class="muted" style="margin-top:8px;">feature_details</div>
        <pre style="white-space:pre-wrap;">{{ JSON.stringify(risk.feature_details, null, 2) }}</pre>
      </div>
      <div class="card" v-else>
        暂未读取到风险识别日志。
      </div>
    </div>

    <!-- 档案 -->
    <div v-if="tab==='profile'">
      <ProfileCard :profile="profile" />
    </div>

    <!-- 进度 -->
    <div v-if="tab==='progress'">
      <div class="card">
        <h3 style="margin:0 0 8px 0;font-size:18px;">阶段历史</h3>
        <table class="table">
          <thead><tr><th>#</th><th>阶段</th><th>时间</th></tr></thead>
          <tbody>
            <tr v-for="(h, idx) in info.history" :key="idx">
              <td>{{ idx+1 }}</td>
              <td>{{ h.stage }}</td>
              <td>{{ h.set_at }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  </div>
  <div v-else class="container"><div class="card">加载中...</div></div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { adminApi } from '@/services/admin'
import QuestionnaireTable from '@/components/QuestionnaireTable.vue'
import DialogueTimeline from '@/components/DialogueTimeline.vue'
import ProfileCard from '@/components/ProfileCard.vue'

const route = useRoute()
const label = decodeURIComponent(route.params.label as string)

const info = ref<any>(null)
const profile = ref<any>(null)
const questionnaires = reactive<Record<string, any[]>>({})
const qRows = ref<any[] | null>(null)
const scoreObj = ref<Record<string, any[]> | null>(null)
const currentQ = ref<{stage: string, qBase: string} | null>(null)

const tab = ref<'questionnaires'|'counseling'|'followup'|'embedded'|'referral'|'profile'|'progress'|'risk'>('questionnaires')
const stages = ['T0','T1','T2','T3','T4']

function lastTime(history: any[]){
  if (!Array.isArray(history) || history.length===0) return '-'
  return history[history.length-1]?.set_at || '-'
}

async function init(){
  info.value = await adminApi.getPatientInfo(label)
  profile.value = await adminApi.getPatientProfile(label).catch(()=>null)
  const qs = await adminApi.listQuestionnaires(label)
  Object.assign(questionnaires, qs)
}

async function openQuestionnaire(stage: string, qBase: string){
  try{
    const data = await adminApi.getQuestionnaireContent(label, stage, qBase)
    qRows.value = data.rows
    currentQ.value = { stage, qBase }
  }catch(e:any){
    alert(e?.response?.data?.detail || '读取问卷失败')
  }
}

async function openScore(stage: string, qBase: string){
  try{
    const data = await adminApi.getQuestionnaireScore(label, stage, qBase)
    scoreObj.value = data
    currentQ.value = { stage, qBase }
  }catch(e:any){
    alert(e?.response?.data?.detail || '没有找到得分结果')
  }
}

// 心理咨询
const dlgStagesCounseling = ['T0','T1','T2','T3','T4']
const dlgStagesFollowup = ['T1','T2','T3','T4']
const dlgStagesEmbedded = ['T0']
const dlgStage = ref('T0')
const fuStage = ref('T1')
const embeddedStage = ref('T0')

const counseling = reactive({ stage: 'T1', records: [] as any[] })
const followup = reactive({ stage: 'T1', records: [] as any[] })
const embedded = reactive({ stage: 'T1', records: [] as any[], results: [] as any[] })
const referral = reactive({ records: [] as any[] })
const risk = ref<any>(null)

async function loadCounseling(){
  const data = await adminApi.getCounseling(label, dlgStage.value)
  counseling.stage = data.stage
  counseling.records = data.records || []
}
async function loadFollowup(){
  const data = await adminApi.getFollowup(label, fuStage.value)
  followup.stage = data.stage
  followup.records = data.records || []
}
async function loadEmbedded(){
  const data = await adminApi.getEmbedded(label, embeddedStage.value)
  embedded.stage = data.stage
  // 优先使用合并后的顺序对话记录；若不存在则把三段合并为一段
  const merged = Array.isArray(data?.combined) && data.combined.length>0
    ? data.combined
    : ([] as any[]).concat(data?.suicide||[], data?.self_harm||[], data?.somatization||[])
  embedded.records = merged
  embedded.results = data.results || []
}
async function loadReferral(){
  const data = await adminApi.getReferral(label)
  referral.records = data.records || []
}

async function loadRisk(){
  try{
    risk.value = await adminApi.getRisk(label)
  }catch{
    risk.value = null
  }
}

watch(tab, (v)=>{
  if(v==='counseling') loadCounseling()
  if(v==='followup') loadFollowup()
  if(v==='embedded') loadEmbedded()
  if(v==='referral') loadReferral()
  if(v==='risk') loadRisk()
})

onMounted(async () => {
  await init()
})
</script>

