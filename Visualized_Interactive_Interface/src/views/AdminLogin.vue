<template>
  <div class="container" style="max-width:480px;">
    <div class="card">
      <h2 style="margin-top:0">管理员登录</h2>
      <form @submit.prevent="onSubmit">
        <div style="margin-bottom:12px;">
          <label>用户名</label>
          <input class="input" v-model.trim="form.username" placeholder="请输入用户名" autocomplete="username" />
        </div>
        <div style="margin-bottom:12px;">
          <label>密码</label>
          <input class="input" v-model.trim="form.password" type="password" placeholder="请输入密码" autocomplete="current-password" />
        </div>
        <div style="display:flex;gap:8px;align-items:center;">
          <button class="btn primary" :disabled="loading">{{ loading? '登录中...' : '登录' }}</button>
          <router-link class="btn" to="/signup">返回报名页</router-link>
        </div>
      </form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '@/store/auth'
import { adminApi } from '@/services/admin'

const form = reactive({ username: '', password: '' })
const loading = ref(false)
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()

async function onSubmit() {
  if (loading.value) return
  if (!form.username || !form.password) {
    alert('请输入用户名和密码')
    return
  }
  loading.value = true
  try {
    const resp = await adminApi.login({ username: form.username, password: form.password })
    auth.setToken(resp.token, resp.username)
    const redirect = (route.query.redirect as string) || '/admin/dashboard'
    router.replace(redirect)
  } catch (e: any) {
    alert(e?.response?.data?.detail || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

