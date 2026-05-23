<template>
  <div>
    <div v-if="loading" style="text-align:center; padding: 24px 0">
      <a-spin />
    </div>
    <div v-else>
      <a-list :data-source="items" bordered>
        <template #renderItem="{ item }">
          <a-list-item>
            <div style="width:100%">
              <div style="font-weight:600; margin-bottom: 8px">{{ item.序号 }}. {{ item.题目 }}</div>
              <div v-if="isFill(item)">
                <a-input v-model:value="form[item.序号]" placeholder="请输入" />
              </div>
              <div v-else-if="isChoice(item)">
                <a-radio-group v-model:value="form[item.序号]" class="q-radio-group">
                  <a-radio v-for="opt in (Array.isArray(item.选项)?item.选项:[])" :key="opt" :value="opt">{{ opt }}</a-radio>
                </a-radio-group>
              </div>
              <div v-else style="color:#999">（非答题项，跳过）</div>
            </div>
          </a-list-item>
        </template>
      </a-list>
      <div v-if="!isComplete" style="margin-top:8px;color:#fa8c16">提示：请完成所有题目后再提交</div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch, computed } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api'
import { usePatientStore } from '../stores/patient'

const route = useRoute()
const patient = usePatientStore()

const props = defineProps<{ questionnaireName: string; answers?: Record<string, string> }>()
const emit = defineEmits(['update:answers','complete-change','missing-change'])

const items = ref<any[]>([])
const loading = ref(false)
const form = ref<Record<string, string>>({})

// 题型判断：仅对“填空题/选择题”纳入必答
function isFill(it: any): boolean {
  return String(it?.题型 || '').trim() === '填空题'
}
function isChoice(it: any): boolean {
  return String(it?.题型 || '').trim() === '选择题'
}

const answerableKeys = computed(() => items.value.filter(it => isFill(it) || isChoice(it)).map((it:any)=> String(it.序号)))

const isComplete = computed(() => {
  const keys = answerableKeys.value
  return keys.length>0 && keys.every(k => String((form.value as any)[k] ?? '').trim() !== '')
})

function getMissing(): string[] {
  const keys = answerableKeys.value
  return keys.filter(k => String((form.value as any)[k] ?? '').trim() === '')
}

watch(
  () => form.value,
  v => {
    emit('update:answers', v)
    emit('update:modelValue', v)
    emit('complete-change', isComplete.value)
    emit('missing-change', getMissing())
  },
  { deep: true }
)

onMounted(async () => {
  loading.value = true
  try {
    // 将患者信息与阶段一起传给后端，记录最近流程为“正在填写该问卷”
    const stageParam = (route.query.stage as string) || undefined
    const res = await api.design(props.questionnaireName, patient.name && patient.id ? { pname: patient.name, patient_id: patient.id, stage: stageParam } : undefined)
    items.value = res.items || []
    // 初始答案回填
    if (props.modelValue) form.value = { ...props.modelValue }
    // 首次也广播一次完整性
    emit('complete-change', isComplete.value)
    emit('missing-change', getMissing())
  } finally {
    loading.value = false
  }
})

// 暴露给父组件的校验能力
defineExpose({ isComplete, getMissing, form, items, isFill, isChoice, answerableKeys })
</script>

<style scoped>
/* 让选择题在移动端换行时保留足够的行间距，避免误触 */
.q-radio-group{display:flex;flex-wrap:wrap;row-gap:10px;column-gap:16px}
.q-radio-group .ant-radio-wrapper{white-space:normal;line-height:1.8;margin:0}
.q-radio-group .ant-radio-wrapper .ant-radio+span{word-break:break-word}
@media (max-width: 420px){
  .q-radio-group{row-gap:12px;column-gap:12px}
}
</style>

