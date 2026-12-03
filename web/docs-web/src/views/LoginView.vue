<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { login } from '../api'
import { loadBootstrap, loadMe, session } from '../session'

const router = useRouter()
const route = useRoute()
const formRef = ref(null)
const loading = ref(false)
const form = reactive({ db: '', login: '', password: '' })
const rules = {
  login: [{ required: true, message: '请输入账号', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}

onMounted(async () => {
  const boot = await loadBootstrap()
  if (boot) form.db = boot.db
  if (boot && boot.logged_in) {
    const ok = await loadMe()
    if (ok) router.replace('/')
  }
})

async function onSubmit() {
  if (formRef.value) {
    const valid = await formRef.value.validate().catch(() => false)
    if (!valid) return
  }
  loading.value = true
  try {
    await login(form.db, form.login.trim(), form.password)
    const ok = await loadMe()
    if (!ok) throw new Error('登录后无法读取账号信息，请联系管理员。')
    ElMessage.success('登录成功')
    const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
    router.replace(redirect.startsWith('/qa/docs') ? redirect.slice('/qa/docs'.length) || '/' : redirect)
  } catch (e) {
    ElMessage.error(e.message || '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-wrap">
    <div class="login-card">
      <h1>资料部工作台</h1>
      <p class="sub">成分合规系统 · 文档 / 事实 / 判定 / 禁用清单</p>
      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" @submit.prevent="onSubmit">
        <el-form-item label="数据库">
          <el-input v-model="form.db" disabled placeholder="自动识别" />
        </el-form-item>
        <el-form-item label="账号" prop="login">
          <el-input v-model="form.login" autocomplete="username" placeholder="请输入账号" @keyup.enter="onSubmit" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="form.password" type="password" show-password autocomplete="current-password" placeholder="请输入密码" @keyup.enter="onSubmit" />
        </el-form-item>
        <el-button type="primary" class="submit" :loading="loading" @click="onSubmit">登 录</el-button>
      </el-form>
      <p class="hint">账号由系统管理员在 ERP 中分配；首次登录请及时修改初始密码。</p>
    </div>
  </div>
</template>

<style scoped>
.submit { width: 100%; }
.hint { margin: 14px 0 0; color: var(--ink-3); font-size: 11.5px; line-height: 18px; }
</style>
