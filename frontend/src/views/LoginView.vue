<template>
  <div class="login-page">
    <div class="login-card anim-fade-up">
      <!-- Logo -->
      <div class="login-logo-row">
        <svg class="login-vortex" viewBox="0 0 32 32" width="36" height="36">
          <defs><path id="lp-petal" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" /></defs>
          <g transform="rotate(-20,16,16)">
            <use href="#lp-petal" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)" />
            <use href="#lp-petal" fill="#555" opacity="0.55" transform="rotate(300,16,16)" />
            <use href="#lp-petal" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)" />
            <use href="#lp-petal" fill="#444" opacity="0.35" transform="rotate(120,16,16)" />
          </g>
          <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9" />
        </svg>
        <span class="login-brand">
          <span class="brand-char brand-y">y</span>
          <span class="brand-char brand-2">2</span>
          <span class="brand-char brand-w">w</span>
        </span>
      </div>
      <p class="login-subtitle">音视频转文字，简单高效</p>

      <!-- 游客访问按钮 -->
      <button class="guest-btn" @click="handleGuestLogin" :disabled="loading">
        <svg v-if="!loading" class="guest-btn-vortex" viewBox="0 0 32 32" width="18" height="18">
          <defs><path id="gb-petal" d="M16,16 C18,8 28,2 31,16 C28,28 18,22 16,16" /></defs>
          <g transform="rotate(-20,16,16)">
            <use href="#gb-petal" fill="#2ADB5C" opacity="0.9" transform="rotate(30,16,16)" />
            <use href="#gb-petal" fill="#555" opacity="0.55" transform="rotate(300,16,16)" />
            <use href="#gb-petal" fill="#2ADB5C" opacity="0.5" transform="rotate(210,16,16)" />
            <use href="#gb-petal" fill="#444" opacity="0.35" transform="rotate(120,16,16)" />
          </g>
          <circle cx="16" cy="16" r="2.5" fill="#2ADB5C" opacity="0.9" />
        </svg>
        <svg v-else class="guest-btn-spin" viewBox="0 0 24 24" width="18" height="18">
          <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="2" fill="none" stroke-dasharray="31.4 31.4" stroke-linecap="round" />
        </svg>
        <span>游客访问</span>
      </button>

      <div class="auth-divider"><span>或</span></div>

      <!-- Tab 切换 -->
      <div class="auth-tabs">
        <button class="auth-tab" :class="{ active: activeTab === 'login' }" @click="activeTab = 'login'">登录</button>
        <button class="auth-tab" :class="{ active: activeTab === 'register' }" @click="activeTab = 'register'">注册</button>
      </div>

      <!-- 登录表单 -->
      <div v-if="activeTab === 'login'" class="auth-form">
        <el-input v-model="loginForm.username" placeholder="登录账号" :prefix-icon="User" size="large" />
        <el-input v-model="loginForm.password" type="password" placeholder="密码" :prefix-icon="Lock" size="large" show-password />
        <div class="captcha-row">
          <el-input v-model="loginForm.captchaAnswer" placeholder="验证码答案" size="large" @keyup.enter="handleLogin" />
          <button class="captcha-btn" @click="refreshCaptcha" :disabled="captchaLoading">
            <span v-if="captchaLoading">加载中...</span>
            <span v-else>{{ captchaQuestion || '获取验证码' }}</span>
          </button>
        </div>
        <button class="submit-btn" @click="handleLogin" :disabled="loginLoading">
          {{ loginLoading ? '登录中...' : '登录' }}
        </button>
      </div>

      <!-- 注册表单 -->
      <div v-if="activeTab === 'register'" class="auth-form">
        <el-input v-model="registerForm.username" placeholder="登录账号（3-20位字母数字下划线）" :prefix-icon="User" size="large" />
        <el-input v-model="registerForm.displayName" placeholder="用户姓名" :prefix-icon="UserFilled" size="large" />
        <el-input v-model="registerForm.password" type="password" placeholder="密码（6-20位）" :prefix-icon="Lock" size="large" show-password />
        <div class="captcha-row">
          <el-input v-model="registerForm.captchaAnswer" placeholder="验证码答案" size="large" @keyup.enter="handleRegister" />
          <button class="captcha-btn" @click="refreshCaptcha" :disabled="captchaLoading">
            <span v-if="captchaLoading">加载中...</span>
            <span v-else>{{ captchaQuestion || '获取验证码' }}</span>
          </button>
        </div>
        <button class="submit-btn" @click="handleRegister" :disabled="registerLoading">
          {{ registerLoading ? '注册中...' : '注册' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock, UserFilled } from '@element-plus/icons-vue'
import api from '../utils/api'
import { authState, guestLogin, login, register, fetchCurrentUser } from '../utils/auth'

const router = useRouter()
const activeTab = ref('login')
const loading = ref(false)
const loginLoading = ref(false)
const registerLoading = ref(false)
const captchaLoading = ref(false)

const captchaId = ref('')
const captchaQuestion = ref('')

const loginForm = ref({ username: '', password: '', captchaAnswer: '' })
const registerForm = ref({ username: '', displayName: '', password: '', captchaAnswer: '' })

onMounted(() => {
  refreshCaptcha()
})

async function refreshCaptcha() {
  captchaLoading.value = true
  try {
    const data = await api.get('/auth/captcha')
    captchaId.value = data.captcha_id
    captchaQuestion.value = data.question
  } catch {
    ElMessage.error('获取验证码失败')
  } finally {
    captchaLoading.value = false
  }
}

async function handleGuestLogin() {
  loading.value = true
  try {
    await guestLogin()
    ElMessage.success('游客登录成功')
    router.push('/')
  } catch (e) {
    ElMessage.error(e.message || '游客登录失败')
  } finally {
    loading.value = false
  }
}

async function handleLogin() {
  if (!loginForm.value.username || !loginForm.value.password || !loginForm.value.captchaAnswer) {
    ElMessage.warning('请填写完整信息')
    return
  }
  loginLoading.value = true
  try {
    await login(
      loginForm.value.username,
      loginForm.value.password,
      captchaId.value,
      loginForm.value.captchaAnswer,
    )
    ElMessage.success('登录成功')
    router.push('/')
  } catch (e) {
    refreshCaptcha()
    ElMessage.error(e.message || '登录失败')
  } finally {
    loginLoading.value = false
  }
}

async function handleRegister() {
  const f = registerForm.value
  if (!f.username || !f.displayName || !f.password || !f.captchaAnswer) {
    ElMessage.warning('请填写完整信息')
    return
  }
  registerLoading.value = true
  try {
    await register(f.username, f.displayName, f.password, captchaId.value, f.captchaAnswer)
    ElMessage.success('注册成功')
    router.push('/')
  } catch (e) {
    refreshCaptcha()
    ElMessage.error(e.message || '注册失败')
  } finally {
    registerLoading.value = false
  }
}
</script>

<style scoped>
.login-page {
  min-height: 100vh;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--y2w-bg);
  position: relative;
}
.login-page::before {
  content: '';
  position: absolute;
  inset: 0;
  pointer-events: none;
  background:
    radial-gradient(ellipse 500px 400px at 30% 30%, rgba(42,219,92,0.08) 0%, transparent 70%),
    radial-gradient(ellipse 400px 400px at 75% 75%, rgba(42,219,92,0.05) 0%, transparent 70%);
}

.login-card {
  width: 420px;
  background: rgba(30,30,30,0.5);
  backdrop-filter: blur(24px);
  -webkit-backdrop-filter: blur(24px);
  border: 1px solid rgba(255,255,255,0.1);
  border-radius: var(--y2w-r-lg);
  padding: 36px 32px 28px;
  box-shadow: 0 8px 32px rgba(0,0,0,0.3), 0 0 0 1px rgba(42,219,92,0.08);
  position: relative;
  z-index: 1;
}

/* Logo 行 */
.login-logo-row {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  margin-bottom: 6px;
}
.login-vortex {
  animation: spinSmooth 8s linear infinite;
}
.login-brand {
  display: inline-flex;
  align-items: baseline;
  font-weight: 800;
  position: relative;
}
.brand-char {
  line-height: 1;
  letter-spacing: -1px;
  transition: all var(--y2w-duration) var(--y2w-ease);
  position: relative;
}
.brand-y {
  color: rgba(255,255,255,0.9);
  font-size: 34px;
  z-index: 3;
  text-shadow: 0 0 24px rgba(42,219,92,0.35);
}
.brand-2 {
  color: var(--y2w-green);
  font-size: 26px;
  z-index: 2;
  margin-left: -5px;
  margin-top: 2px;
  opacity: 0.85;
}
.brand-w {
  color: rgba(255,255,255,0.7);
  font-size: 22px;
  z-index: 1;
  margin-left: -3px;
  margin-top: 4px;
  opacity: 0.65;
}
.login-logo-row:hover .brand-y {
  color: #fff;
  text-shadow: 0 0 28px rgba(42,219,92,0.55);
}
.login-logo-row:hover .brand-2 {
  opacity: 1;
  text-shadow: 0 0 14px rgba(42,219,92,0.35);
}
.login-logo-row:hover .brand-w {
  opacity: 0.85;
  color: var(--y2w-green-light);
}

.login-subtitle {
  text-align: center;
  color: var(--y2w-text-muted);
  font-size: 13px;
  margin-bottom: 24px;
}

/* 游客访问按钮 */
.guest-btn {
  width: 100%;
  height: 44px;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  background: rgba(255,255,255,0.06);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid rgba(255,255,255,0.1);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-text-h);
  font-size: 15px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.guest-btn:hover:not(:disabled) {
  border-color: rgba(42,219,92,0.4);
  color: var(--y2w-green);
  background: rgba(42,219,92,0.08);
  box-shadow: 0 0 12px rgba(42,219,92,0.06);
}
.guest-btn:disabled { opacity: 0.5; cursor: not-allowed; }
.guest-btn-vortex { animation: spinSmooth 8s linear infinite; }
.guest-btn-spin { animation: spinSmooth 1s linear infinite; color: var(--y2w-green); }

/* 分隔线 */
.auth-divider {
  display: flex;
  align-items: center;
  margin: 16px 0;
  color: var(--y2w-text-muted);
  font-size: 12px;
}
.auth-divider::before, .auth-divider::after {
  content: ''; flex: 1; height: 1px; background: var(--y2w-border);
}
.auth-divider span { padding: 0 12px; }

/* Tab 切换 */
.auth-tabs {
  display: flex;
  margin-bottom: 16px;
  background: rgba(255,255,255,0.04);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border-radius: var(--y2w-r-sm);
  padding: 3px;
}
.auth-tab {
  flex: 1;
  padding: 8px 0;
  background: transparent;
  border: none;
  border-radius: calc(var(--y2w-r-sm) - 2px);
  color: var(--y2w-text-muted);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.auth-tab.active {
  background: rgba(42,219,92,0.12);
  color: var(--y2w-green);
  box-shadow: 0 0 8px rgba(42,219,92,0.06);
}

/* 表单 */
.auth-form { display: flex; flex-direction: column; gap: 12px; }

/* 验证码行 */
.captcha-row { display: flex; gap: 8px; }
.captcha-row .el-input { flex: 1; }
.captcha-btn {
  white-space: nowrap;
  padding: 0 14px;
  background: rgba(255,255,255,0.05);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-green);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.captcha-btn:hover:not(:disabled) { border-color: rgba(42,219,92,0.3); background: rgba(42,219,92,0.08); }
.captcha-btn:disabled { opacity: 0.5; cursor: not-allowed; }

/* 提交按钮 */
.submit-btn {
  width: 100%;
  height: 42px;
  background: rgba(42,219,92,0.2);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid rgba(42,219,92,0.35);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-green);
  font-size: 15px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  box-shadow: 0 0 12px rgba(42,219,92,0.06);
}
.submit-btn:hover:not(:disabled) { background: rgba(42,219,92,0.32); border-color: rgba(42,219,92,0.5); color: #fff; box-shadow: 0 0 16px rgba(42,219,92,0.12); }
.submit-btn:disabled { opacity: 0.5; cursor: not-allowed; }

@keyframes spinSmooth {
  from { transform: rotate(0deg); }
  to   { transform: rotate(360deg); }
}
</style>
