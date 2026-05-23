<template>
  <div class="container" v-if="detail && basic">
    <div class="card">
      <div class="row">
        <div class="col">
          <div><strong>患者：</strong>{{ label }}</div>
          <div><strong>当前阶段：</strong>{{ basic.current_stage || '-' }}</div>
          <div><strong>触发来源：</strong>{{ reviewMeta.source_label || reviewMeta.source || detail?.review_meta?.source_label || detail?.review_meta?.source || basic?.human_review_meta?.source || '-' }}</div>
          <div><strong>触发风险等级：</strong>{{ reviewMeta.risk_level || basic?.human_review_meta?.risk_level || '-' }}</div>
        </div>
        <div class="col">
          <div><strong>风险组：</strong>{{ basic.risk_group || '-' }}</div>
          <div><strong>最近阶段时间：</strong>{{ lastTime(basic.history) }}</div>
          <div><strong>触发原因：</strong>{{ reviewMeta.reason || basic?.human_review_meta?.reason || '-' }}</div>
        </div>
      </div>
    </div>

    <div class="card">
      <h3 style="margin:0 0 12px 0;font-size:18px;">对话汇总</h3>
      <!-- 改为单列自上而下排列，不再左右两列 -->
      <div>
        <div class="card" style="margin-bottom:12px;">
          <h4 style="margin:0 0 8px 0;">心理咨询</h4>
          <div v-for="(records, stage) in detail.counseling" :key="'c-'+stage" style="margin-bottom:10px;">
            <div class="muted">阶段：{{ stage }}</div>
            <DialogueTimeline :records="records" :patientLabel="label" />
          </div>
          <div v-if="Object.keys(detail.counseling||{}).length===0" class="muted">暂无记录</div>
        </div>
        <div class="card">
          <h4 style="margin:0 0 8px 0;">加强随访</h4>
          <div v-for="(records, stage) in detail.followup" :key="'f-'+stage" style="margin-bottom:10px;">
            <div class="muted">阶段：{{ stage }}</div>
            <DialogueTimeline :records="records" :patientLabel="label" />
          </div>
          <div v-if="Object.keys(detail.followup||{}).length===0" class="muted">暂无记录</div>
        </div>
      </div>
      <div class="card" style="margin-top:12px;">
        <h4 style="margin:0 0 8px 0;">嵌入式问答</h4>
        <div v-for="(obj, stage) in detail.embedded" :key="'e-'+stage" style="margin-bottom:12px;">
          <div class="muted">阶段：{{ stage }}</div>
          <DialogueTimeline :records="(obj && obj.combined) || []" :patientLabel="label" />
          <div v-if="obj && obj.screening_results && obj.screening_results.length" class="card">
            <div class="muted">判定日志</div>
            <pre style="white-space:pre-wrap;">{{ JSON.stringify(obj.screening_results, null, 2) }}</pre>
          </div>
        </div>
        <div v-if="Object.keys(detail.embedded||{}).length===0" class="muted">暂无记录</div>
      </div>

      <div class="card">
        <h4 style="margin:0 0 8px 0;">专业转诊</h4>
        <pre style="white-space:pre-wrap;">{{ JSON.stringify(detail.referral||[], null, 2) }}</pre>
      </div>
    </div>

    <div class="card">
      <div style="display:flex;gap:8px;">
        <button class="btn primary" :disabled="loading" @click="onApprove">允许继续</button>
        <button class="btn danger" :disabled="loading" @click="onReject">不允许继续（进入专业转诊）</button>
      </div>
    </div>
  </div>
  <div v-else class="container"><div class="card">加载中...</div></div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { adminApi } from '@/services/admin'
import DialogueTimeline from '@/components/DialogueTimeline.vue'

const route = useRoute()
const router = useRouter()
const label = decodeURIComponent(route.params.label as string)

const detail = ref<any>(null)
const basic = ref<any>(null)
const reviewMeta = ref<any>({})
const remark = ref('')
const loading = ref(false)

function lastTime(history: any[]){
  if (!Array.isArray(history) || history.length===0) return '-'
  return history[history.length-1]?.set_at || '-'
}

async function load(){
  try{
    detail.value = await adminApi.getReviewDetail(label)
    basic.value = detail.value.basic
    reviewMeta.value = detail.value.basic?.human_review_meta || {}
    if (reviewMeta.value && !reviewMeta.value.source_label) {
      const src = String(reviewMeta.value.source || '').trim().toLowerCase()
      reviewMeta.value.source_label = src === 'sensitive_word'
        ? '敏感词触发'
        : src === 'embedded'
          ? '嵌入式问答触发'
          : src === 'follow_up'
            ? '加强随访触发'
            : src === 'counseling'
              ? '心理咨询触发'
              : src === 'referral'
                ? '转诊触发'
                : src || '-'
    }
  }catch(e:any){
    console.error(e)
  }
}

async function onApprove(){
  if (loading.value) return
  loading.value = true
  try{
    await adminApi.approveReview(label)
    alert('已允许继续，回到进入审核前的流程。')
    router.replace(`/admin/review?ts=${Date.now()}`)
  }catch(e:any){
    alert(e?.response?.data?.detail || '处理失败')
  }finally{
    loading.value = false
  }
}

async function onReject(){
  if (loading.value) return
  if (!confirm('确认不允许继续并进入专业转诊？')) return
  loading.value = true
  try{
    await adminApi.rejectReview(label)
    alert('已进入专业转诊流程。')
    router.replace(`/admin/review?ts=${Date.now()}`)
  }catch(e:any){
    alert(e?.response?.data?.detail || '处理失败')
  }finally{
    loading.value = false
  }
}

onMounted(load)
</script>

