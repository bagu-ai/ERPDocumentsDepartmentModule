import { createRouter, createWebHistory } from 'vue-router'
import { isAuthed, loadMe } from './session'

const routes = [
  { path: '/login', name: 'login', component: () => import('./views/LoginView.vue'), meta: { public: true, title: '登录' } },
  { path: '/', name: 'dashboard', component: () => import('./views/DashboardView.vue'), meta: { title: '工作台' } },
  { path: '/documents', name: 'documents', component: () => import('./views/DocumentListView.vue'), meta: { title: '文档台账' } },
  { path: '/documents/:id', name: 'document', component: () => import('./views/DocumentDetailView.vue'), meta: { title: '文档详情' } },
  { path: '/checks', name: 'checks', component: () => import('./views/CheckSummaryView.vue'), meta: { title: '待核汇总' } },
  { path: '/facts', name: 'facts', component: () => import('./views/FactListView.vue'), meta: { title: '事实列表' } },
  { path: '/facts/new', name: 'fact-new', component: () => import('./views/FactEntryView.vue'), meta: { title: '事实录入' } },
  { path: '/banlists', name: 'banlists', component: () => import('./views/BanlistView.vue'), meta: { title: '禁用清单' } },
  { path: '/formulas', name: 'formulas', component: () => import('./views/FormulaView.vue'), meta: { title: '配方成分' } },
  { path: '/batches', name: 'batches', component: () => import('./views/BatchView.vue'), meta: { title: '批次作业' } },
  { path: '/batches/new', name: 'batch-new', component: () => import('./views/NewBatchView.vue'), meta: { title: '新建作业单' } },
  { path: '/batches/:id', name: 'batch', component: () => import('./views/BatchView.vue'), meta: { title: '批次作业' } },
  { path: '/batches/:id/flow', name: 'batch-flow', component: () => import('./views/BatchView.vue'), meta: { title: '作业流程' } },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory('/qa/docs'),
  routes,
})

router.beforeEach(async (to) => {
  if (to.meta.public) return true
  if (isAuthed()) return true
  const ok = await loadMe()
  if (!ok) return { name: 'login', query: { redirect: to.fullPath } }
  return true
})

router.afterEach((to) => {
  document.title = to.meta && to.meta.title ? `${to.meta.title} · 资料部工作台` : '资料部工作台'
})

export default router
