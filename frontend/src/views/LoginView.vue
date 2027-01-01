<template>
  <div class="login-page">
    <aside class="login-art">
      <router-link class="ink-brand" to="/" aria-label="Y2W 首页" />
      <h1>让声音落笔成文</h1>
    </aside>
    <div class="login-card anim-fade-up">
      <router-link to="/" class="quiet-action">← 返回转写</router-link>
      <h2>{{ { login: '登录', register: '注册', reset: '找回密码' }[activeTab] }}</h2>
      <p>同步你的转写任务、文集与笔记</p>
      <div class="auth-tabs ink-tabs">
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
      <!-- 游客访问按钮 -->
      <button v-if="activeTab === 'login'" class="guest-btn" @click="handleGuestLogin" :disabled="loading">
        <svg v-if="!loading" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 6 0 0 1 16 0v2"/></svg>
        <svg v-else class="guest-btn-spin" viewBox="0 0 24 24" width="18" height="18">
          <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="2" fill="none" stroke-dasharray="31.4 31.4" stroke-linecap="round" />
        </svg>
        <span>游客访问</span>
      </button>

    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { User, Lock, UserFilled } from '@element-plus/icons-vue'
import api from '../utils/api'
import { authState, guestLogin, login, register, fetchCurrentUser, sendSmsCode, phoneLogin } from '../utils/auth'
import { showCaptcha } from '../utils/captcha'

const router = useRouter()
const route = useRoute()
const activeTab = ref('login')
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
.login-page { min-height:100dvh; display:grid; grid-template-columns:1.2fr 1fr; align-items:center; gap:6vw; padding:22px }
.login-art { align-self:stretch; min-height:600px; position:relative; isolation:isolate; overflow:hidden; padding:clamp(28px,5vw,76px); border-radius:20px; display:flex; flex-direction:column; gap:10vh }
.login-art::before { content:''; position:absolute; inset:0; z-index:-1; background:url('/river-dawn.webp') 76% center / cover; filter:var(--art-filter); mask-image:linear-gradient(var(--y2w-river-fade),var(--y2w-river-fade) 25%,black 53%) }
.login-art h1,.login-card h2 { color:var(--y2w-text-h) }
.login-art h1 { font:650 clamp(32px,3vw,54px)/1.5 var(--y2w-serif); letter-spacing:.04em }
.login-card { width:min(100%,420px); padding:28px 0; min-width:0 }
.login-card h2 { margin-top:30px; font:650 30px/1.5 var(--y2w-font); letter-spacing:.02em }
.login-card p { font-size:14px; color:var(--y2w-text-muted); margin:6px 0 22px }
.auth-tabs { border-bottom:1px solid var(--line); margin-bottom:20px }
.login-mode-tabs { display:flex; gap:18px }
.login-mode-tab { color:var(--y2w-text-muted); font-size:14px; border:0; background:none; cursor:pointer; padding:5px 0 }
.login-mode-tab.active { color:var(--y2w-green); font-weight:600 }
.guest-btn { display:flex; align-items:center; justify-content:center; gap:8px; background:none; border:1px solid var(--line); color:var(--y2w-text); width:100%; height:46px; margin-top:12px; border-radius:10px; cursor:pointer }
.guest-btn:hover { background:var(--y2w-green-glow) }
.login-card .submit-btn { font-size:16px; min-height:46px; margin-top:6px }
.login-card :deep(.el-input__wrapper) { min-height:48px }
@media(max-width:820px) {
  .login-page { display:flex; flex-direction:column; gap:0; padding:0 24px 34px; overflow:hidden }
  .login-art { min-height:170px; margin:0 -24px; border-radius:0; padding:22px 24px; gap:18px }
  .login-art::before { background-position:77% center; mask-image:linear-gradient(90deg,transparent, var(--y2w-river-fade) 40%,black 85%) }
  .login-art h1 { font-size:25px }
  .login-card { padding-top:8px }
  .login-card h2 { margin-top:14px; font-size:27px }
  .login-card p { margin-bottom:6px }
}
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
.submit-btn { width:100% }
button:disabled { opacity:.55; cursor:wait }
</style>
