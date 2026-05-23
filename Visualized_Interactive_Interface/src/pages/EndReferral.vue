<template>
  <a-card title="研究流程调整说明" :bordered="false" style="max-width: 920px; margin: 0 auto">
    <a-typography-paragraph style="white-space: pre-wrap">{{ finalMessage }}</a-typography-paragraph>
    <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:16px">
      <router-link class="ant-btn" to="/login">返回登录</router-link>
      <router-link class="ant-btn" to="/signup">返回报名页</router-link>
    </div>
  </a-card>
</template>

<script setup lang="ts">
import { ref } from 'vue'

const finalMessage = ref(
  '感谢你这段时间的真诚分享。\n\n' +
  '在之前的对话中，我们关注到您提到的一些心理困扰可能已超出当前支持方式的适用范围。为更好地保障您的心理健康，我们已为你提供了就近的专业心理咨询机构或心理援助热线信息，建议您优先联系这些平台，以获得更及时、深入的支持。\n\n' +
  '因此，我们将停止您继续参与智能体对话研究。\n\n' +
  '但我们的关怀与支持不会中断，后续将有工作人员通过你预留的联系方式与您联系，请你保持通讯畅通。再次感谢你的信任与参与，也请你记得：主动寻求专业帮助是照顾自己非常重要的一步。'
)
</script>
