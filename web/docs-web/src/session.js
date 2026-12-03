import { reactive } from 'vue'
import { api, UnauthorizedError } from './api'

export const session = reactive({
  ready: false,
  db: '',
  app: '资料部工作台',
  me: null,
  error: '',
})

export function isAuthed() {
  return !!(session.me && session.me.uid)
}

export function canIssue() {
  return !!(session.me && session.me.can_issue)
}

export async function loadBootstrap() {
  try {
    const data = await api.bootstrap()
    session.db = data.db || ''
    session.app = data.app || session.app
    return data
  } catch (e) {
    session.error = e.message
    return null
  }
}

// 返回 true=已登录；false=未登录（不抛错，交给路由守卫跳登录页）
export async function loadMe() {
  try {
    session.me = await api.me()
    session.ready = true
    return true
  } catch (e) {
    session.me = null
    session.ready = true
    if (!(e instanceof UnauthorizedError)) session.error = e.message
    return false
  }
}

export function clearSession() {
  session.me = null
}
