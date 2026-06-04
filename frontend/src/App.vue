1<template>
  <div id="app-layout">
    <!-- Header（登录页不显示） -->
    <header v-if="showHeader" class="app-header">
      <div class="header-content">
        <div class="logo anim-fade-up" @click="$router.push('/')">
          <!-- 漩涡图标 -->
          <svg class="logo-vortex" viewBox="0 0 32 32" width="26" height="26">
            <defs>
              <path id="petal" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" />
            </defs>
            <g transform="rotate(-20,16,16)">
              <use href="#petal" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)" />
              <use href="#petal" fill="#555555" opacity="0.55" transform="rotate(300,16,16)" />
              <use href="#petal" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)" />
              <use href="#petal" fill="#444444" opacity="0.35" transform="rotate(120,16,16)" />
            </g>
            <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9" />
          </svg>
          <span class="title"><span class="title-y">y</span><span class="title-rest">2w</span></span>
        </div>

        <!-- 右侧用户菜单 -->
        <div class="header-right">
          <template v-if="authState.user">
            <el-dropdown trigger="click" @command="handleCommand">
              <span class="user-trigger">
                <span class="user-name">{{ authState.user.display_name }}</span>
                <el-tag
                  class="user-type-tag"
                  :type="userTagType"
                  size="small"
                  effect="dark"
                  round
                >{{ userTypeLabel }}</el-tag>
                <el-icon><ArrowDown /></el-icon>
              </span>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item disabled>
                    <span class="dropdown-info">{{ authState.user.username }}</span>
                  </el-dropdown-item>
                  <el-dropdown-item divided command="profile">
                    <el-icon><User /></el-icon>个人主页
                  </el-dropdown-item>
                  <el-dropdown-item command="logout">
                    <el-icon><SwitchButton /></el-icon>退出登录
                  </el-dropdown-item>
                  <el-dropdown-item divided disabled>
                    <div class="dropdown-links">
                      <a href="https://gitee.com/holawood/y2w" target="_blank">Gitee</a>
                      <span class="link-sep">|</span>
                      <span class="wechat-copy" @click.stop="copyWechat" title="点击复制">微信: XcYuOr3656</span>
                    </div>
                  </el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </template>
        </div>
      </div>
    </header>

    <!-- Main Content with page transition -->
    <main class="app-main" :class="{ 'app-main--full': !showHeader }">
      <router-view v-slot="{ Component }">
        <transition name="slide-fade" mode="out-in">
          <component :is="Component" />
        </transition>
      </router-view>
    </main>
  </div>
</template>

<script setup>
import { computed, onMounted } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { ArrowDown, User, SwitchButton } from '@element-plus/icons-vue'
import { authState, fetchCurrentUser, logout } from './utils/auth'

const router = useRouter()
const route = useRoute()

const showHeader = computed(() => route.name !== 'Login')

const userTypeLabel = computed(() => {
  const map = { guest: '游客', user: '正式', admin: '管理员', top: 'TOP' }
  return map[authState.user?.user_type] || ''
})

const userTagType = computed(() => {
  const map = { guest: 'info', user: '', admin: 'warning', top: 'danger' }
  return map[authState.user?.user_type] || 'info'
})

function copyWechat() {
  navigator.clipboard.writeText('XcYuOr3656').then(() => {
    ElMessage.success('已复制微信号')
  }).catch(() => {
    ElMessage.warning('复制失败，请手动复制')
  })
}

async function handleCommand(cmd) {
  if (cmd === 'profile') {
    router.push('/profile')
  } else if (cmd === 'logout') {
    try {
      await ElMessageBox.confirm('确定要退出登录吗？', '退出确认', {
        confirmButtonText: '退出',
        cancelButtonText: '取消',
        type: '',
      })
      await logout()
      ElMessage.success('已退出登录')
      router.push('/login')
    } catch {
      // 取消
    }
  }
}

// 监听 401 事件
onMounted(() => {
  fetchCurrentUser()

  window.addEventListener('auth:unauthorized', () => {
    authState.user = null
    router.push('/login')
  })
})
</script>

<style>
#app-layout {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

/* Header */
.app-header {
  background: rgba(0,0,0,0.6);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border-bottom: 1px solid rgba(255,255,255,0.06);
  display: flex;
  align-items: center;
  padding: 0 20px;
  height: 46px;
  position: sticky;
  top: 0;
  z-index: 10;
}

.header-content {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  max-width: 1800px;
  margin: 0 auto;
}

.logo {
  display: flex;
  align-items: center;
  gap: 8px;
  cursor: pointer;
  transition: opacity var(--y2w-duration) var(--y2w-ease);
}
.logo:hover {
  opacity: 0.8;
}

.title {
  font-size: 20px;
  font-weight: 700;
  color: #fff;
  letter-spacing: 3px;
}
.title-y {
  font-size: 24px;
}
.title-rest {
  color: var(--y2w-green);
}

/* 右侧用户菜单 */
.header-right {
  display: flex;
  align-items: center;
  gap: 8px;
}

.user-trigger {
  display: flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  color: var(--y2w-text);
  transition: color var(--y2w-duration) var(--y2w-ease);
}
.user-trigger:hover {
  color: var(--y2w-text-h);
}

.user-name {
  font-size: 14px;
  font-weight: 500;
  max-width: 120px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.user-type-tag {
  font-size: 11px !important;
  padding: 0 6px !important;
  height: 20px !important;
  line-height: 18px !important;
}

.login-trigger {
  background: transparent;
  border: 1px solid var(--y2w-border-light);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-text);
  padding: 4px 14px;
  font-size: 13px;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.login-trigger:hover {
  border-color: var(--y2w-green-border);
  color: var(--y2w-green);
}

.dropdown-info {
  color: var(--y2w-text-muted);
  font-size: 12px;
}

.dropdown-links {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--y2w-text-muted);
}
.dropdown-links a {
  color: var(--y2w-green);
}
.link-sep {
  color: var(--y2w-border);
}
.wechat-copy {
  cursor: pointer;
  user-select: all;
  transition: color var(--y2w-duration) var(--y2w-ease);
}
.wechat-copy:hover {
  color: var(--y2w-green);
}


/* Main */
.app-main {
  flex: 1;
  max-width: 1800px;
  margin: 0 auto;
  width: 100%;
  padding: 20px 20px 36px;
}
.app-main--full {
  max-width: 100%;
  padding: 0;
}
</style>