<template>
  <div class="card">
    <h3 style="margin:0 0 8px 0;font-size:18px;">患者档案</h3>
    <div v-if="!profile" class="muted">暂无档案</div>
    <div v-else>
      <div class="row">
        <div class="col">
          <label class="muted">患者当前主要困扰</label>
          <ul>
            <li v-for="(it, idx) in (profile['患者当前主要困扰']||[])" :key="idx">{{ it }}</li>
            <li v-if="!profile['患者当前主要困扰'] || profile['患者当前主要困扰'].length===0" class="muted">无</li>
          </ul>
        </div>
        <div class="col">
          <label class="muted">最近发生的重要事件</label>
          <ul>
            <li v-for="(it, idx) in (profile['最近发生的重要事件']||[])" :key="idx">{{ it }}</li>
            <li v-if="!profile['最近发生的重要事件'] || profile['最近发生的重要事件'].length===0" class="muted">无</li>
          </ul>
        </div>
      </div>
      <div class="row">
        <div class="col">
          <label class="muted">主要情绪</label>
          <ul>
            <li v-for="(it, idx) in (profile['主要情绪']||[])" :key="idx">{{ it }}</li>
            <li v-if="!profile['主要情绪'] || profile['主要情绪'].length===0" class="muted">无</li>
          </ul>
        </div>
        <div class="col">
          <label class="muted">睡眠情况</label>
          <ul>
            <li v-for="(it, idx) in (profile['睡眠情况']||[])" :key="idx">{{ it }}</li>
            <li v-if="!profile['睡眠情况'] || profile['睡眠情况'].length===0" class="muted">无</li>
          </ul>
        </div>
      </div>
      <div class="row">
        <div class="col">
          <label class="muted">躯体化症状</label>
          <ul>
            <li v-for="(it, idx) in (profile['躯体化症状']||[])" :key="idx">{{ it }}</li>
            <li v-if="!profile['躯体化症状'] || profile['躯体化症状'].length===0" class="muted">无</li>
          </ul>
        </div>
        <div class="col">
          <label class="muted">to-do-list 项目与完成情况</label>
          <ul>
            <li v-for="(it, idx) in (profile['to-do-list 项目与完成情况']||[])" :key="idx" style="margin-bottom:12px;padding:8px;background:#f9f9f9;border-radius:4px;">
              <div><strong>制定阶段：</strong>{{ it['制定阶段'] || '-' }}</div>
              <div><strong>任务：</strong>{{ it['任务'] || '-' }}</div>
              <div><strong>完成情况：</strong>{{ it['完成情况'] || '-' }}</div>
              <div v-if="Array.isArray(it['未完成的障碍']) && it['未完成的障碍'].length>0"><strong>未完成的障碍：</strong>{{ it['未完成的障碍'].join('、') }}</div>
            </li>
            <li v-if="!profile['to-do-list 项目与完成情况'] || profile['to-do-list 项目与完成情况'].length===0" class="muted">无</li>
          </ul>
        </div>
      </div>
      <div>
        <label class="muted">患者最近阅读的推文标题及其相关感受</label>
        <ul>
          <li v-for="(it, idx) in (profile['患者最近阅读的推文标题及其相关感受']||[])" :key="idx">
            <div><strong>推文标题：</strong>{{ it['推文标题'] || '-' }}</div>
            <div><strong>阅读感受：</strong>{{ it['阅读感受'] || '-' }}</div>
          </li>
          <li v-if="!profile['患者最近阅读的推文标题及其相关感受'] || profile['患者最近阅读的推文标题及其相关感受'].length===0" class="muted">无</li>
        </ul>
      </div>
    </div>
  </div>
</template>
<script setup lang="ts">
const props = defineProps<{ profile: any }>()
</script>

