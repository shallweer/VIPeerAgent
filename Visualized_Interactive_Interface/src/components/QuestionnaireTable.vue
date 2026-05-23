<template>
  <div>
    <table class="table">
      <thead>
        <tr>
          <th v-for="col in columns" :key="col">{{ col }}</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(row, idx) in rows" :key="idx">
          <td v-for="col in columns" :key="col">{{ formatCell(row[col]) }}</td>
        </tr>
        <tr v-if="!rows || rows.length===0"><td :colspan="columns.length" class="muted">暂无数据</td></tr>
      </tbody>
    </table>
  </div>
</template>
<script setup lang="ts">
const props = defineProps<{ rows: any[]; columns?: string[] }>()
const columns = props.columns || (props.rows && props.rows.length>0 ? Object.keys(props.rows[0]) : ['序号','题目','答案'])
function formatCell(v:any){
  if (v===null || v===undefined) return ''
  if (Array.isArray(v)) return v.join(', ')
  return String(v)
}
</script>

