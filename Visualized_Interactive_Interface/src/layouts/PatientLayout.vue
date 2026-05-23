<template>
  <div class="patient-layout">
    <!-- 顶部导航栏 -->
    <div class="patient-header">
      <div class="header-content">
        <div class="logo">
          <span class="logo-icon">🏥</span>
          <span class="logo-text">虚拟同伴智能体</span>
        </div>
        <div class="user-info" v-if="patient.name && patient.id">
          <span class="user-name">{{ patient.name }} ({{ patient.id }})</span>
          <span class="user-stage">{{ patient.displayStage }}</span>
          <button class="btn-logout" @click="handleLogout">退出登录</button>
        </div>
      </div>
    </div>
    
    <!-- 主要内容区域 -->
    <div class="patient-main">
      <div class="container">
        <router-view />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'
import { usePatientStore } from '../stores/patient'
import { Modal } from 'ant-design-vue'

const router = useRouter()
const patient = usePatientStore()

function handleLogout() {
  Modal.confirm({
    title: '确认退出',
    content: '退出登录后，您需要重新输入姓名和编号才能继续使用。确定要退出吗？',
    okText: '确定退出',
    cancelText: '取消',
    onOk() {
      // 清除患者信息
      patient.reset()
      // 跳转到登录页
      router.push('/login')
    }
  })
}
</script>

<style scoped>
.patient-layout {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background: #f5f7fa;
}

.patient-header {
  background: #fff;
  border-bottom: 1px solid #e5e7eb;
  box-shadow: 0 1px 3px rgba(0, 0, 0, 0.05);
  position: sticky;
  top: 0;
  z-index: 100;
}

.header-content {
  max-width: 1200px;
  margin: 0 auto;
  padding: 12px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.logo {
  display: flex;
  align-items: center;
  gap: 8px;
  font-weight: 600;
  font-size: 16px;
  color: #111;
}

.logo-icon {
  font-size: 24px;
}

.logo-text {
  color: #2f88ff;
}

.user-info {
  display: flex;
  align-items: center;
  gap: 12px;
}

.user-name {
  font-size: 14px;
  color: #374151;
  font-weight: 500;
}

.user-stage {
  display: inline-block;
  padding: 4px 10px;
  border-radius: 999px;
  background: #eef5ff;
  color: #2f88ff;
  font-size: 12px;
  font-weight: 500;
}

.btn-logout {
  padding: 6px 14px;
  border: 1px solid #d1d5db;
  background: #fff;
  border-radius: 6px;
  cursor: pointer;
  font-size: 13px;
  color: #6b7280;
  transition: all 0.2s;
}

.btn-logout:hover {
  background: #f9fafb;
  border-color: #9ca3af;
  color: #374151;
}

.patient-main {
  flex: 1;
  padding: 20px 0;
}

/* 响应式设计 */
@media (max-width: 768px) {
  .header-content {
    flex-direction: column;
    gap: 12px;
    align-items: flex-start;
  }
  
  .user-info {
    width: 100%;
    justify-content: space-between;
  }
  
  .logo-text {
    font-size: 14px;
  }
}
</style>

