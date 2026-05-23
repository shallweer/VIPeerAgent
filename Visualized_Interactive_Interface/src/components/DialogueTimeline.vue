<template>
  <div>
    <div v-if="!records || records.length===0" class="muted">暂无对话记录</div>
    <div v-else>
      <div v-for="(item, idx) in records" :key="idx" style="padding:10px 12px;border:1px solid #eee;border-radius:8px;margin-bottom:10px;">
        <div v-if="assistantText(item)" style="margin-bottom:6px;">
          <strong>小慰：</strong>
          <span style="word-break: break-all;">{{ assistantText(item) }}</span>
        </div>
        <div v-if="patientText(item)">
          <strong>{{ patientLabel || guessPatientKey(item) }}：</strong>
          <span style="word-break: break-all;">{{ patientText(item) }}</span>
        </div>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
const props = defineProps<{ records: any[]; patientLabel?: string }>()
function assistantText(it: any){
  return (it && (it['小慰'] ?? it['assistant'] ?? it['Assistant'])) || ''
}
function guessPatientKey(it: any){
  if (!it) return '患者'
  const keys = Object.keys(it).filter(k => k !== '小慰' && k !== 'assistant' && k !== 'Assistant')
  return keys[0] || '患者'
}
function patientText(it: any){
  if (!it) return ''
  if (props.patientLabel && it[props.patientLabel] !== undefined) return it[props.patientLabel]
  const k = guessPatientKey(it)
  return it[k]
}
</script>

