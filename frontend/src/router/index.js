import { createRouter, createWebHistory } from 'vue-router'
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
    path: '/reviews',
    name: 'Reviews',
    component: () => import('../views/ReviewView.vue'),
  },
  {
    path: '/feedback',
    name: 'Feedback',
    component: () => import('../views/FeedbackView.vue'),
  },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 路由守卫：未登录时跳转到登录页
router.beforeEach(async (to, _from, next) => {
  // 首次加载时尝试获取用户信息
  if (!authState.loaded) {
    await fetchCurrentUser()
  }

  // 已登录或访问公开页面，放行
  if (authState.user || to.meta.public) {
    // 已登录时访问 /login，重定向到首页
    if (authState.user && to.name === 'Login') {
      next({ name: 'Home' })
      return
    }
    next()
    return
  }

  // 未登录，跳转登录页
  next({ name: 'Login' })
})

export default router
