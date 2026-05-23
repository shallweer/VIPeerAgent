<template>
  <div class="layout">
    <aside class="sidebar">
      <div style="font-weight:600;margin-bottom:8px;">管理后台</div>
      <router-link to="/admin/dashboard" class="navlink" :class="{active: $route.path.startsWith('/admin/dashboard')}">仪表盘</router-link>
      <router-link to="/admin/patients" class="navlink" :class="{active: $route.path.startsWith('/admin/patients')}">患者数据</router-link>
      <router-link to="/admin/review" class="navlink" :class="{active: $route.path.startsWith('/admin/review')}">人工审核</router-link>
      <router-link to="/admin/flow-control" class="navlink" :class="{active: $route.path.startsWith('/admin/flow-control')}">流程控制</router-link>
    </aside>
    <div style="flex:1;display:flex;flex-direction:column;min-width:0;">
      <div class="header">
        <div>虚拟同伴智能体</div>
        <div style="display:flex;align-items:center;gap:12px;">
          <span class="muted">{{ username }}</span>
          <button class="btn" @click="logout">退出</button>
        </div>
      </div>
      <main class="main">
        <router-view />
      </main>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { useAuthStore } from '@/store/auth'
import { useRouter } from 'vue-router'
const auth = useAuthStore()
const router = useRouter()
const username = computed(() => auth.username || 'admin')
function logout(){
  auth.logout()
  router.replace('/admin/login')
}
</script>

