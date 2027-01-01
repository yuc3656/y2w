<template>
  <div class="login-page">
    <div class="login-card anim-fade-up">
      <router-link class="ink-brand" to="/"><img src="/favicon.svg" width="40" height="40" alt="" />Y2W</router-link>
      <p class="login-subtitle">登录后同步转写任务、笔记和文集</p>

      <!-- 游客访问按钮 -->
      <button class="guest-btn" @click="handleGuestLogin" :disabled="loading">
        <svg v-if="!loading" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 6 0 0 1 16 0v2"/></svg>
        <svg v-else class="guest-btn-spin" viewBox="0 0 24 24" width="18" height="18">
          <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="2" fill="none" stroke-dasharray="31.4 31.4" stroke-linecap="round" />
        </svg>
        <span>游客访问</span>
      </button>

      <div class="auth-divider"><span>或</span></div>

      <!-- Tab 切换 -->
      <div class="auth-tabs">
        <div class="auth-tab-slider" :style="authSliderStyle"></div>
        <button class="auth-tab" :class="{ active: activeTab === 'login' }" @click="activeTab = 'login'">登录</button>
        <button class="auth-tab" :class="{ active: activeTab === 'register' }" @click="activeTab = 'register'">注册</button>
        <button class="auth-tab" :class="{ active: activeTab === 'reset' }" @click="activeTab = 'reset'">忘记密码</button>
      </div>

      <!-- 登录表单 -->
      <div v-show="activeTab === 'login'" class="auth-form">
        <!-- 登录方式切换 -->
        <div class="login-mode-tabs">
          <button class="login-mode-tab" :class="{ active: loginMode === 'password' }" @click="loginMode = 'password'">账号密码</button>
          <button class="login-mode-tab" :class="{ active: loginMode === 'phone' }" @click="loginMode = 'phone'">手机号</button>
        </div>

        <!-- 账号密码登录 -->
        <div v-if="loginMode === 'password'" style="display:flex;flex-direction:column;gap:12px">
          <el-input v-model="loginForm.username" placeholder="登录账号" :prefix-icon="User" size="large" />
          <el-input v-model="loginForm.password" type="password" placeholder="密码" :prefix-icon="Lock" size="large" show-password @keyup.enter="handleLogin" />
          <button class="submit-btn" @click="handleLogin" :disabled="loginLoading">
            {{ loginLoading ? '登录中...' : '登录' }}
          </button>
        </div>

        <!-- 手机号登录 -->
        <div v-if="loginMode === 'phone'" style="display:flex;flex-direction:column;gap:12px">
          <el-input v-model="phoneLoginForm.phone" placeholder="手机号（11位）" size="large" maxlength="11" />
          <div class="sms-code-row">
            <el-input v-model="phoneLoginForm.smsCode" placeholder="短信验证码" size="large" maxlength="6" />
            <button class="captcha-btn sms-btn" @click="handlePhoneLoginSendSms" :disabled="phoneLoginSmsCd > 0">
              <span v-if="phoneLoginSmsCd > 0">{{ phoneLoginSmsCd }}s</span>
              <span v-else>获取验证码</span>
            </button>
          </div>
          <button class="submit-btn" @click="handlePhoneLogin" :disabled="phoneLoginLoading">
            {{ phoneLoginLoading ? '登录中...' : '登录' }}
          </button>
        </div>
      </div>

      <!-- 忘记密码表单 -->
      <div v-show="activeTab === 'reset'" class="auth-form">
        <el-input v-model="resetForm.phone" placeholder="已绑定的手机号" size="large" maxlength="11" />
        <div class="sms-code-row">
          <el-input v-model="resetForm.smsCode" placeholder="短信验证码" size="large" maxlength="6" />
          <button class="captcha-btn sms-btn" @click="handleResetSendSms" :disabled="resetSmsCountdown > 0">
            <span v-if="resetSmsCountdown > 0">{{ resetSmsCountdown }}s</span>
            <span v-else>获取验证码</span>
          </button>
        </div>
        <el-input v-model="resetForm.newPassword" type="password" placeholder="新密码（6-20位）" :prefix-icon="Lock" size="large" show-password />
        <button class="submit-btn" @click="handleResetPassword" :disabled="resetLoading">
          {{ resetLoading ? '重置中...' : '重置密码' }}
        </button>
      </div>

      <!-- 注册表单 -->
      <div v-show="activeTab === 'register'" class="auth-form">
        <el-input v-model="registerForm.username" placeholder="登录账号（3-20位字母数字下划线）" :prefix-icon="User" size="large" />
        <el-input v-model="registerForm.displayName" placeholder="用户姓名" :prefix-icon="UserFilled" size="large" />
        <el-input v-model="registerForm.password" type="password" placeholder="密码（6-20位）" :prefix-icon="Lock" size="large" show-password />
        <div class="sms-row">
          <el-input v-model="registerForm.phone" placeholder="手机号（11位）" size="large" maxlength="11" />
          <div class="sms-code-row">
            <el-input v-model="registerForm.smsCode" placeholder="短信验证码" size="large" maxlength="6" />
            <button class="captcha-btn sms-btn" @click="handleSendSms" :disabled="smsCountdown > 0">
              <span v-if="smsCountdown > 0">{{ smsCountdown }}s</span>
              <span v-else>获取验证码</span>
            </button>
          </div>
        </div>
        <button class="submit-btn" @click="handleRegister" :disabled="registerLoading">
          {{ registerLoading ? '注册中...' : '注册' }}
        </button>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock, UserFilled } from '@element-plus/icons-vue'
import api from '../utils/api'
import { authState, guestLogin, login, register, fetchCurrentUser, sendSmsCode, phoneLogin } from '../utils/auth'
import { showCaptcha } from '../utils/captcha'

const router = useRouter()
const route = useRoute()
const activeTab = ref('login')
const tabKeys = ['login', 'register', 'reset']
const authSliderStyle = computed(() => {
  const idx = tabKeys.indexOf(activeTab.value)
  return { transform: `translateX(${idx * 100}%)` }
})
const loading = ref(false)
const loginLoading = ref(false)
const registerLoading = ref(false)
const smsCountdown = ref(0)

const loginMode = ref('password')
const loginForm = ref({ username: '', password: '' })
const phoneLoginForm = ref({ phone: '', smsCode: '' })
const phoneLoginLoading = ref(false)
const phoneLoginSmsCd = ref(0)
const registerForm = ref({ username: '', displayName: '', password: '', phone: '', smsCode: '' })
const resetForm = ref({ phone: '', smsCode: '', newPassword: '', captchaAnswer: '' })
const resetLoading = ref(false)
const resetSmsCountdown = ref(0)

function redirectAfterAuth() {
  const redirect = typeof route.query.redirect === 'string' ? route.query.redirect : '/'
  router.replace(redirect.startsWith('/') && !redirect.startsWith('//') ? redirect : '/')
}

async function handleGuestLogin() {
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  loading.value = true
  try {
    await guestLogin(captchaParam)
    ElMessage.success('游客登录成功')
    redirectAfterAuth()
  } catch (e) {
    ElMessage.error(e.message || '游客登录失败')
  } finally {
    loading.value = false
  }
}

async function handleLogin() {
  if (!loginForm.value.username || !loginForm.value.password) {
    ElMessage.warning('请填写账号和密码')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  loginLoading.value = true
  try {
    await login(loginForm.value.username, loginForm.value.password, captchaParam)
    ElMessage.success('登录成功')
    redirectAfterAuth()
  } catch (e) {
    ElMessage.error(e.message || '登录失败')
  } finally {
    loginLoading.value = false
  }
}

async function handlePhoneLoginSendSms() {
  const phone = phoneLoginForm.value.phone
  if (!phone || !/^1\d{10}$/.test(phone)) {
    ElMessage.warning('请输入正确的手机号')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  try {
    await sendSmsCode(phone, captchaParam, 'phone_login')
    ElMessage.success('验证码已发送')
    startSmsCountdown(phoneLoginSmsCd)
  } catch (e) {
    if (e.message && e.message.includes('60秒')) startSmsCountdown(phoneLoginSmsCd)
    ElMessage.error(e.message || '发送失败')
  }
}

async function handlePhoneLogin() {
  const f = phoneLoginForm.value
  if (!f.phone || !f.smsCode) {
    ElMessage.warning('请填写手机号和验证码')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  phoneLoginLoading.value = true
  try {
    await phoneLogin(f.phone, f.smsCode, captchaParam)
    ElMessage.success('登录成功')
    redirectAfterAuth()
  } catch (e) {
    ElMessage.error(e.message || '登录失败')
  } finally {
    phoneLoginLoading.value = false
  }
}

function startSmsCountdown(duration) {
  const timer = setInterval(() => {
    duration.value--
    if (duration.value <= 0) clearInterval(timer)
  }, 1000)
  duration.value = 60
}

async function handleSendSms() {
  const phone = registerForm.value.phone
  if (!phone || !/^1\d{10}$/.test(phone)) {
    ElMessage.warning('请输入正确的手机号')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  try {
    await sendSmsCode(phone, captchaParam)
    ElMessage.success('验证码已发送')
    startSmsCountdown(smsCountdown)
  } catch (e) {
    if (e.message && e.message.includes('60秒')) {
      startSmsCountdown(smsCountdown)
    }
    ElMessage.error(e.message || '发送失败')
  }
}

async function handleRegister() {
  const f = registerForm.value
  if (!f.username || !f.displayName || !f.password) {
    ElMessage.warning('请填写完整信息')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  registerLoading.value = true
  try {
    await register(f.username, f.displayName, f.password, f.phone, f.smsCode, captchaParam)
    ElMessage.success('注册成功')
    redirectAfterAuth()
  } catch (e) {
    ElMessage.error(e.message || '注册失败')
  } finally {
    registerLoading.value = false
  }
}

async function handleResetSendSms() {
  const phone = resetForm.value.phone
  if (!phone || !/^1\d{10}$/.test(phone)) {
    ElMessage.warning('请输入正确的手机号')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  try {
    await sendSmsCode(phone, captchaParam, 'reset_password')
    ElMessage.success('验证码已发送')
    startSmsCountdown(resetSmsCountdown)
  } catch (e) {
    if (e.message && e.message.includes('60秒')) {
      startSmsCountdown(resetSmsCountdown)
    }
    ElMessage.error(e.message || '发送失败')
  }
}

async function handleResetPassword() {
  const f = resetForm.value
  if (!f.phone || !f.smsCode || !f.newPassword) {
    ElMessage.warning('请填写完整信息')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  resetLoading.value = true
  try {
    await api.post('/auth/reset-password', {
      phone: f.phone,
      sms_code: f.smsCode,
      new_password: f.newPassword,
      captcha_verify_param: captchaParam,
    }, { skipAuthPrompt: true })
    ElMessage.success('密码重置成功，请返回登录')
    activeTab.value = 'login'
    resetForm.value = { phone: '', smsCode: '', newPassword: '' }
  } catch (e) {
    ElMessage.error(e.message || '重置失败')
  } finally {
    resetLoading.value = false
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
    radial-gradient(ellipse 500px 400px at 30% 30%, var(--y2w-deco-1) 0%, transparent 70%),
    radial-gradient(ellipse 400px 400px at 75% 75%, var(--y2w-deco-2) 0%, transparent 70%);
}

.login-card {
  width: 420px;
  background: var(--y2w-glass-bg);
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-lg);
  padding: 36px 32px 28px;
  box-shadow: 0 4px 20px var(--y2w-shadow-color), inset 0 1px 0 var(--y2w-bg-4), 0 0 0 1px var(--y2w-green-glow);
  position: relative;
  z-index: 1;
}

/* Logo 行 */
.login-card .ink-brand { display:flex; justify-content:center; margin-bottom:12px; }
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
  background: var(--y2w-bg-3);
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-text-h);
  font-size: 15px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.guest-btn:hover:not(:disabled) {
  border-color: var(--y2w-green-border-hover);
  color: var(--y2w-green);
  background: var(--y2w-green-surface-soft);
  box-shadow: 0 0 12px var(--y2w-green-glow);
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
  position: relative; display: flex;
  margin-bottom: 16px;
  background: var(--y2w-bg-2);
  border-radius: var(--y2w-r-sm);
  padding: 3px;
}
.auth-tab-slider {
  position: absolute; top: 3px; left: 3px;
  width: calc(100% / 3 - 2px); height: calc(100% - 6px);
  background: var(--y2w-bg-6);
  border: 1px solid var(--y2w-border-stronger);
  border-radius: 6px;
  box-shadow: inset 0 1px 0 var(--y2w-bg-8), inset 0 -1px 0 var(--y2w-bg-3), 0 1px 4px var(--y2w-inset-lo);
  transition: transform 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  z-index: 0; pointer-events: none;
}
.auth-tab {
  flex: 1; position: relative; z-index: 1;
  padding: 8px 0;
  background: transparent;
  border: none;
  border-radius: 6px;
  color: var(--y2w-text-muted);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: color 0.25s ease;
}
.auth-tab.active {
  color: var(--y2w-text-h);
}

/* 登录方式切换 */
.login-mode-tabs {
  display: flex;
  margin-bottom: 12px;
  background: var(--y2w-bg-2);
  border-radius: var(--y2w-r-sm);
  padding: 2px;
}
.login-mode-tab {
  flex: 1;
  padding: 5px 0;
  background: transparent;
  border: none;
  border-radius: calc(var(--y2w-r-sm) - 2px);
  color: var(--y2w-text-muted);
  font-size: 13px;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.login-mode-tab.active {
  background: var(--y2w-green-surface);
  color: var(--y2w-green);
}

/* 表单 */
.auth-form { display: flex; flex-direction: column; gap: 12px; }

/* 验证码行 */
.captcha-row { display: flex; gap: 8px; }
.captcha-row .el-input { flex: 1; }
/* 短信行 */
.sms-row { display: flex; flex-direction: column; gap: 8px; }
.sms-code-row { display: flex; gap: 8px; }
.sms-code-row .el-input { flex: 1; }
.sms-btn { min-width: 90px; }
.captcha-btn {
  white-space: nowrap;
  padding: 0 14px;
  background: var(--y2w-bg-3);
  border: 1px solid var(--y2w-glass-border);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-green);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.captcha-btn:hover:not(:disabled) { border-color: var(--y2w-green-border-strong); background: var(--y2w-green-surface-soft); }
.captcha-btn:disabled { opacity: 0.5; cursor: not-allowed; }

/* 提交按钮 */
.submit-btn {
  width: 100%;
  height: 42px;
  background: var(--y2w-green-muted);
  border: 1px solid var(--y2w-green-border-strong);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-green);
  font-size: 15px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  box-shadow: 0 0 8px var(--y2w-green-glow), inset 0 1px 0 var(--y2w-deco-1);
}
.submit-btn:hover:not(:disabled) { background: var(--y2w-green-surface-hover); border-color: var(--y2w-green-border-active); color: var(--y2w-text-h); box-shadow: 0 0 12px var(--y2w-green-glow-strong), inset 0 1px 0 var(--y2w-green-glow-strong); }
.submit-btn:disabled { opacity: 0.5; cursor: not-allowed; }

@keyframes spinSmooth {
  from { transform: rotate(0deg); }
  to   { transform: rotate(360deg); }
}
</style>
