<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { loadMe, loadBootstrap, session, clearSession } from './session'
import { logout } from './api'

const route = useRoute()
const router = useRouter()
const isLogin = computed(() => route.name === 'login')
const title = computed(() => (route.meta && route.meta.title) || '工作台')
const userName = computed(() => (session.me && (session.me.name || session.me.login)) || '')

const nav = [
  { path: '/', label: '工作台', icon: 'Odometer' },
  { path: '/batches', label: '批次作业', icon: 'FolderOpened' },
  { path: '/documents', label: '文档台账', icon: 'Document' },
  { path: '/checks', label: '待核汇总', icon: 'DataAnalysis' },
  { path: '/facts/new', label: '事实录入', icon: 'EditPen' },
  { path: '/facts', label: '事实列表', icon: 'Tickets' },
  { path: '/banlists', label: '禁用清单', icon: 'Warning' },
  { path: '/formulas', label: '配方成分', icon: 'Files' },
]
const planned = [
  { label: '判定明细', icon: 'List' },
  { label: '素材图证', icon: 'Picture' },
  { label: '模板投影', icon: 'CopyDocument' },
  { label: '规则执行', icon: 'SetUp' },
  { label: '字段注册', icon: 'Grid' },
]

async function onLogout() {
  try {
    await ElMessageBox.confirm('确定退出登录？', '提示', { confirmButtonText: '退出', cancelButtonText: '取消', type: 'warning' })
  } catch (e) {
    return
  }
  await logout()
  clearSession()
  ElMessage.success('已退出登录')
  router.replace({ name: 'login' })
}

async function boot() {
  await loadBootstrap()
  await loadMe()
}
boot()
</script>

<template>
  <router-view v-if="isLogin" />
  <div v-else class="shell">
    <aside class="side">
      <div class="brand">
        <div class="mark">资料</div>
        <div class="brand-text">
          <strong>资料部工作台</strong>
          <span>成分合规 · QA/QC</span>
        </div>
      </div>

      <el-menu :default-active="route.path" router class="side-menu" background-color="#0f172a" text-color="#cbd5e1" active-text-color="#ffffff">
        <el-menu-item v-for="item in nav" :key="item.path" :index="item.path">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </el-menu-item>
      </el-menu>

      <div class="side-group-title">二期功能</div>
      <div class="planned">
        <div v-for="item in planned" :key="item.label" class="planned-item" :title="item.label + '（二期开放）'">
          <el-icon><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
          <em>待开放</em>
        </div>
      </div>

      <div class="side-foot">
        <span class="dot" /> 数据库 {{ session.db || '—' }}
      </div>
    </aside>

    <section class="main">
      <header class="topbar">
        <div class="crumb">
          <span class="root">资料部</span>
          <el-icon><ArrowRight /></el-icon>
          <span>{{ title }}</span>
        </div>
        <div class="top-right">
          <el-dropdown trigger="click">
            <span class="user">
              <el-avatar :size="24">{{ userName.slice(0, 1) }}</el-avatar>
              <span class="uname">{{ userName }}</span>
              <el-icon><CaretBottom /></el-icon>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item disabled>账号：{{ session.me && session.me.login }}</el-dropdown-item>
                <el-dropdown-item disabled>签发权限：{{ session.me && session.me.can_issue ? '有' : '无' }}</el-dropdown-item>
                <el-dropdown-item divided @click="onLogout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>
      <main class="content">
        <router-view />
      </main>
    </section>
  </div>
</template>

<style scoped>
.shell { display: flex; height: 100%; }
.side {
  width: 216px;
  flex-shrink: 0;
  background: #0f172a;
  color: #cbd5e1;
  display: flex;
  flex-direction: column;
  padding-bottom: 8px;
  overflow-y: auto;
}
.brand { display: flex; align-items: center; gap: 10px; padding: 16px 16px 14px; }
.brand .mark {
  width: 34px; height: 34px; border-radius: 8px;
  background: linear-gradient(135deg, #2563eb, #1e40af);
  color: #fff; font-weight: 700; font-size: 14px;
  display: grid; place-items: center; letter-spacing: 1px;
}
.brand-text { display: flex; flex-direction: column; line-height: 1.35; }
.brand-text strong { color: #fff; font-size: 14px; font-weight: 600; }
.brand-text span { color: #94a3b8; font-size: 11px; }
.side-menu { border-right: none; }
.side-menu :deep(.el-menu-item) { height: 40px; line-height: 40px; font-size: 13px; }
.side-menu :deep(.el-menu-item.is-active) { background: #1d4ed8 !important; }
.side-group-title { color: #64748b; font-size: 11px; padding: 14px 18px 6px; letter-spacing: .5px; }
.planned { display: flex; flex-direction: column; }
.planned-item {
  display: flex; align-items: center; gap: 8px;
  padding: 7px 18px; color: #64748b; font-size: 12.5px; cursor: not-allowed;
}
.planned-item em { font-style: normal; font-size: 10px; color: #475569; border: 1px solid #334155; border-radius: 3px; padding: 0 3px; margin-left: auto; }
.side-foot { margin-top: auto; padding: 10px 18px; color: #64748b; font-size: 11px; display: flex; align-items: center; gap: 6px; }
.side-foot .dot { width: 6px; height: 6px; border-radius: 50%; background: #22c55e; }
.main { flex: 1; display: flex; flex-direction: column; min-width: 0; }
.topbar {
  height: 48px; flex-shrink: 0; background: #fff; border-bottom: 1px solid var(--line);
  display: flex; align-items: center; justify-content: space-between; padding: 0 20px;
}
.crumb { display: flex; align-items: center; gap: 6px; color: var(--ink-3); font-size: 12.5px; }
.crumb .root { color: var(--ink-2); }
.crumb :deep(svg) { width: 12px; height: 12px; }
.top-right .user { display: flex; align-items: center; gap: 8px; cursor: pointer; color: var(--ink-2); }
.top-right .uname { font-size: 12.5px; }
.content { flex: 1; overflow: auto; }
</style>
