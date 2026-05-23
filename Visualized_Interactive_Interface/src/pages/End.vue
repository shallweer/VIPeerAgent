<template>
  <a-card title="智能体运行已结束" :bordered="false" style="max-width: 920px; margin: 0 auto">
    <a-typography-paragraph style="white-space: pre-wrap">{{ finalMessage }}</a-typography-paragraph>
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:16px">
      <router-link class="ant-btn" to="/login">返回登录</router-link>
      <router-link class="ant-btn" to="/signup">返回报名页</router-link>
    </div>
  </a-card>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'

const route = useRoute()

const DEFAULT_MSG = (
  '感谢你过去这段时间的真诚分享。我们的智能体心理咨询对话，到这里就暂时告一段落了。\n\n' +
  '这段特别的对话旅程虽然结束了，但我们的研究支持还在继续。为了全面评估这次对话的长期效果，在接下来的一周内，我们的研究助理会通过你预留的联系方式与你取得联系。\n\n' +
  '届时，会邀请你线上完成几份简短的后续评估问卷，这能帮助我们了解你近期的感受和变化。同时，可能还会有一个简单的随访交流。希望您能保持通讯畅通。\n\n' +
  '再次衷心感谢你一路的坚持。你的每一次参与，都为这项帮助更多青少年的研究提供了无比珍贵的支持。祝你一切顺利！'
)

const finalMessage = computed(() => decodeURIComponent((route.query.message as string) || '') || DEFAULT_MSG)
</script>

