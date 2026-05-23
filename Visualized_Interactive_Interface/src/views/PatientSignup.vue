<template>
  <div class="container">
    <div class="card">
      <h2>虚拟同伴智能体 - 患者报名</h2>
      <p class="muted">本页面为演示报名界面（前端静态页）。患者端实际问卷与流程由现有后端/CLI 实现。本页仅用于在底部提供管理员登录入口。</p>
      <ul>
        <li>若您是患者，请通过研究团队提供的正式入口进行问卷与治疗流程。</li>
        <li>若您是管理员，请使用下方入口登录管理后台。</li>
      </ul>
      <div class="entry-cards">
        <router-link to="/login" class="entry-card primary-card">
          <div class="entry-card-title">如果您已经报名成功，请点击此进入登陆界面</div>
          <div class="entry-card-subtitle">进入登录界面</div>
        </router-link>

        <router-link to="/questionnaire" class="entry-card secondary-card">
          <div class="entry-card-title">如果您忘记了专属编号，请点击此查询编号</div>
          <div class="entry-card-subtitle">查询专属编号</div>
        </router-link>

        <router-link to="/admin/login" class="entry-card admin-card">
          <div class="entry-card-title">管理员入口：管理员登录</div>
          <div class="entry-card-subtitle">进入管理员后台</div>
        </router-link>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts"></script>

<style scoped>
.entry-cards {
  margin-top: 24px;
  display: grid;
  gap: 16px;
}

.entry-card {
  display: block;
  padding: 20px 22px;
  border-radius: 18px;
  text-decoration: none;
  border: 1px solid #e5e7eb;
  background: linear-gradient(180deg, #ffffff 0%, #f8fafc 100%);
  box-shadow: 0 10px 25px rgba(15, 23, 42, 0.06);
  transition: transform 0.18s ease, box-shadow 0.18s ease, border-color 0.18s ease;
}

.entry-card:hover {
  transform: translateY(-2px);
  box-shadow: 0 14px 32px rgba(15, 23, 42, 0.12);
  border-color: #cbd5e1;
}

.entry-card-title {
  font-size: 20px;
  font-weight: 800;
  line-height: 1.5;
  color: #0f172a;
}

.entry-card-subtitle {
  margin-top: 8px;
  font-size: 15px;
  font-weight: 700;
  color: #2563eb;
}

.primary-card {
  border-left: 6px solid #2563eb;
}

.secondary-card {
  border-left: 6px solid #8b5cf6;
}

.admin-card {
  border-left: 6px solid #f59e0b;
}
</style>
