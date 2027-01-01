import { createRouter, createWebHistory } from 'vue-router'
import { ElMessageBox } from 'element-plus'
import { authState, fetchCurrentUser } from '../utils/auth'

const routes = [
  {
    path: '/login',
    name: 'Login',
    component: () => import('../views/LoginView.vue'),
    meta: { public: true },
  },
  {
    path: '/',
    name: 'Home',
    component: () => import('../views/HomeView.vue'),
  },
  {
    path: '/task/:taskId',
    name: 'TaskDetail',
    component: () => import('../views/TaskDetailView.vue'),
  },
  {
    path: '/profile',
    name: 'Profile',
    component: () => import('../views/ProfileView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/library',
    name: 'DocLibrary',
    component: () => import('../views/DocLibraryView.vue'),
  },
  {
    path: '/library/:id',
    name: 'DocLibraryDetail',
    component: () => import('../views/DocLibraryDetailView.vue'),
  },
  {
    path: '/search',
    name: 'DocumentSearch',
    component: () => import('../views/SearchResultsView.vue'),
  },
  {
    path: '/reviews', redirect: '/library',
  },
  {
    path: '/feedback',
    name: 'Feedback',
    component: () => import('../views/FeedbackView.vue'),
    meta: { requiresAuth: true },
  },
  {
    path: '/history',
    name: 'ReadingHistory',
    component: () => import('../views/ReadingHistoryView.vue'),
    meta: { requiresAuth: true },
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior(to, from, savedPosition) {
    if (savedPosition) return savedPosition
    if (from.name !== to.name) return { top: 0, behavior: 'instant' }
  },
})

// 公开页面直接浏览；仅进入账号专属页面时询问是否登录。
router.beforeEach(async (to, from) => {
  // 首次加载时尝试获取用户信息
  if (!authState.loaded) {
    await fetchCurrentUser()
  }

  if (authState.user && to.name === 'Login') {
    return { name: 'Home' }
  }

  if (!authState.user && to.meta.requiresAuth) {
    try {
      await ElMessageBox.confirm('该页面需要登录账号，是否前往登录页面？', '需要登录', {
        confirmButtonText: '前往登录',
        cancelButtonText: '继续浏览',
        showClose: false,
        closeOnClickModal: false,
        lockScroll: false,
        autofocus: false,
        customClass: 'login-confirm-box',
        cancelButtonClass: 'login-confirm-cancel',
        confirmButtonClass: 'login-confirm-primary',
      })
      return { name: 'Login', query: { redirect: to.fullPath } }
    } catch {
      return from.name ? false : { name: 'DocLibrary', query: { tab: 'shared' } }
    }
  }

  return true
})

export default router
