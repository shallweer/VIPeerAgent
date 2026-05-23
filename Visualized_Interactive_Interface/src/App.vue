<template>
  <router-view />
</template>

<script setup lang="ts">
</script>

<style>
:root{
  --brand:#2f88ff;
}
*{box-sizing:border-box}
html,body,#app{height:100%;margin:0;padding:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,Ubuntu,Cantarell,Noto Sans,sans-serif}
a{color:var(--brand);text-decoration:none}
a:hover{text-decoration:underline}
.container{max-width:1200px;margin:0 auto;padding:16px}
.card{background:#fff;border:1px solid #e5e7eb;border-radius:8px;padding:16px;margin-bottom:16px}
.table{width:100%;border-collapse:collapse}
.table th,.table td{border-bottom:1px solid #eee;padding:8px;text-align:left}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;background:#eef5ff;color:#2f88ff;font-size:12px}
.btn{display:inline-block;padding:8px 12px;border:1px solid #d1d5db;background:#fff;border-radius:6px;cursor:pointer}
.btn.primary{background:var(--brand);border-color:var(--brand);color:#fff}
.btn.danger{background:#ef4444;border-color:#ef4444;color:#fff}
.btn.link{border:none;background:none;color:var(--brand);padding:0}
.input{padding:8px 10px;border:1px solid #d1d5db;border-radius:6px;width:100%}
.row{display:flex;gap:12px;flex-wrap:wrap}
.col{flex:1 1 300px}
.header{display:flex;align-items:center;justify-content:space-between;padding:12px 16px;border-bottom:1px solid #eee}
.sidebar{width:240px;border-right:1px solid #eee;padding:16px}
.main{flex:1;padding:16px}
.layout{display:flex;min-height:100vh}
.navlink{display:block;padding:8px 10px;border-radius:6px;color:#111}
.navlink.active{background:#f5f7fb}
.tabbar{display:flex;gap:8px;margin-bottom:12px;border-bottom:1px solid #eee}
.tabbar .tab{padding:8px 12px;border-bottom:2px solid transparent;cursor:pointer}
.tabbar .tab.active{border-color:var(--brand);color:var(--brand)}
.muted{color:#6b7280}
</style>
