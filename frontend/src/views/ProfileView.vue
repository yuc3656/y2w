<template>
  <div class="profile-page anim-fade-up">
    <el-page-header @back="$router.push('/')" title="返回" content="个人主页" />

    <div class="profile-content">
      <!-- 基本信息卡片 -->
      <div class="info-card">
        <h3 class="card-title">基本信息</h3>
        <div class="info-grid">
          <div class="info-item">
            <span class="info-label">编号</span>
            <span class="info-value">{{ user?.user_no }}</span>
          </div>
          <div class="info-item">
            <span class="info-label">账号</span>
            <span class="info-value">{{ user?.username }}</span>
          </div>
          <div class="info-item">
            <span class="info-label">姓名</span>
            <span class="info-value">{{ user?.display_name }}</span>
          </div>
          <div class="info-item">
            <span class="info-label">类型</span>
            <el-tag :type="userTagType" size="small" effect="dark" round>{{ userTypeLabel }}</el-tag>
          </div>
          <div class="info-item" v-if="user?.phone">
            <span class="info-label">认证手机号</span>
            <span class="info-value">{{ user.phone }}</span>
          </div>
          <div class="info-item">
            <span class="info-label">创建时间</span>
            <span class="info-value">{{ formatDate(user?.created_at) }}</span>
          </div>
        </div>
      </div>

      <!-- 配额信息 -->
      <div class="info-card">
        <h3 class="card-title">本月额度</h3>
        <div v-if="quotaInfo?.unlimited" class="quota-row">
          <div class="quota-item">
            <span class="quota-val" style="color: var(--y2w-green)">无限制</span>
          </div>
        </div>
        <div v-else class="quota-row">
          <div class="quota-item">
            <span class="quota-label">总额度</span>
            <span class="quota-val">{{ formatDuration(quotaInfo?.total_seconds || 0) }}</span>
          </div>
          <div class="quota-item">
            <span class="quota-label">已使用</span>
            <span class="quota-val">{{ formatDuration(quotaInfo?.used_seconds || 0) }}</span>
          </div>
          <div class="quota-item">
            <span class="quota-label">剩余</span>
            <span class="quota-val" style="color: var(--y2w-green)">{{ formatDuration(quotaInfo?.remaining_seconds || 0) }}</span>
          </div>
        </div>
      </div>

      <!-- 游客转正 -->
      <div v-if="user?.user_type === 'guest'" class="info-card">
        <h3 class="card-title">游客转正</h3>
        <p class="card-desc">设置登录账号、姓名、密码并绑定手机号后，您将升级为正式账号，可以通过账号密码登录。</p>
        <div class="form-grid">
          <el-input v-model="upgradeForm.username" placeholder="登录账号（3-20位字母数字下划线）" size="large" />
          <el-input v-model="upgradeForm.display_name" placeholder="用户姓名" size="large" />
          <el-input v-model="upgradeForm.password" type="password" placeholder="密码（6-20位）" size="large" show-password />
          <el-input v-model="upgradeForm.phone" placeholder="手机号（11位）" size="large" maxlength="11" />
          <div class="sms-code-row">
            <el-input v-model="upgradeForm.smsCode" placeholder="短信验证码" size="large" maxlength="6" />
            <button class="captcha-btn-2" @click="handleUpgradeSendSms" :disabled="upgradeSmsCountdown > 0">
              <span v-if="upgradeSmsCountdown > 0">{{ upgradeSmsCountdown }}s</span>
              <span v-else>获取验证码</span>
            </button>
          </div>
          <button class="action-btn" @click="handleUpgrade" :disabled="upgradeLoading">
            {{ upgradeLoading ? '提交中...' : '确认转正' }}
          </button>
        </div>
      </div>

      <!-- 绑定手机号 -->
      <div v-if="showPhoneBinding" class="info-card">
        <h3 class="card-title">绑定手机号</h3>
        <p class="card-desc">近期因有恶意攻击消耗 ASR 额度，为保障正常用户的权益，需要绑定手机号后才能解锁正式用户权益（每月5小时免费时长）。未绑定期间，您的账号将按游客标准限制（每月1小时）。</p>
        <div class="form-grid">
          <el-input v-model="phoneForm.phone" placeholder="手机号（11位）" size="large" maxlength="11" />
          <div class="sms-code-row">
            <el-input v-model="phoneForm.smsCode" placeholder="短信验证码" size="large" maxlength="6" />
            <button class="captcha-btn-2" @click="handleSendBindSms" :disabled="phoneSmsCountdown > 0">
              <span v-if="phoneSmsCountdown > 0">{{ phoneSmsCountdown }}s</span>
              <span v-else>获取验证码</span>
            </button>
          </div>
          <button class="action-btn" @click="handleBindPhone" :disabled="phoneBindLoading">
            {{ phoneBindLoading ? '绑定中...' : '确认绑定' }}
          </button>
        </div>
      </div>

      <!-- 修改显示名 -->
      <div v-if="user?.user_type !== 'guest'" class="info-card">
        <h3 class="card-title">修改显示名</h3>
        <div class="form-grid">
          <el-input v-model="displayNameForm.display_name" placeholder="新的显示名" size="large" />
          <button class="action-btn" @click="handleChangeDisplayName" :disabled="dnLoading">
            {{ dnLoading ? '修改中...' : '修改' }}
          </button>
        </div>
      </div>

      <!-- 修改密码 -->
      <div v-if="user?.user_type !== 'guest'" class="info-card">
        <h3 class="card-title">修改密码</h3>
        <div class="form-grid">
          <el-input v-model="passwordForm.old_password" type="password" placeholder="原密码" size="large" show-password />
          <el-input v-model="passwordForm.new_password" type="password" placeholder="新密码（6-20位）" size="large" show-password />
          <button class="action-btn" @click="handleChangePassword" :disabled="pwLoading">
            {{ pwLoading ? '修改中...' : '修改密码' }}
          </button>
        </div>
      </div>

      <!-- 管理员/TOP: 用户管理 Tab -->
      <div v-if="isAdmin" class="info-card">
        <h3 class="card-title">用户管理</h3>
        <el-table :data="userList" stripe size="small" v-loading="userListLoading">
          <el-table-column prop="user_no" label="编号" width="80" />
          <el-table-column prop="display_name" label="姓名" width="120">
            <template #default="{ row }">
              <span>{{ row.display_name || '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="username" label="账号" width="140" />
          <el-table-column prop="user_type" label="类型" width="90">
            <template #default="{ row }">
              <el-tag :type="getUserTagType(row.user_type)" size="small" effect="dark" round>
                {{ getUserTypeLabel(row.user_type) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="80">
            <template #default="{ row }">
              <span class="status-text">{{ row.status === 'active' ? '正常' : '禁用' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="last_login_at" label="最后登录" width="160">
            <template #default="{ row }">
              <span>{{ formatDate(row.last_login_at) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="180">
            <template #default="{ row }">
              <template v-if="row.user_type !== 'top'">
                <el-button
                  size="small"
                  class="tbl-action-btn"
                  :class="row.status === 'active' ? 'tbl-action-btn-danger' : 'tbl-action-btn-default'"
                  @click="handleToggleStatus(row)"
                >{{ row.status === 'active' ? '禁用' : '启用' }}</el-button>
                <el-button
                  v-if="isTopUser"
                  size="small"
                  class="tbl-action-btn tbl-action-btn-default"
                  @click="handleToggleAdmin(row)"
                >{{ row.user_type === 'admin' ? '取消管理员' : '设为管理员' }}</el-button>
              </template>
            </template>
          </el-table-column>
        </el-table>
        <div class="pagination-row" v-if="userTotal > userPageSize">
          <el-pagination
            small
            layout="prev, pager, next"
            :total="userTotal"
            :page-size="userPageSize"
            v-model:current-page="userPage"
            @current-change="loadUserList"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../utils/api'
import { authState, fetchCurrentUser, isAdmin as isAdminFn, isTop as isTopFn, sendSmsCode, bindPhone } from '../utils/auth'
import { loadCaptchaConfig, showCaptcha } from '../utils/captcha'

const user = computed(() => authState.user)
const isAdmin = computed(() => isAdminFn())
const isTopUser = computed(() => isTopFn())

const userTypeLabel = computed(() => {
  const map = { guest: '游客', user: '正式', admin: '管理员', top: 'TOP' }
  return map[user.value?.user_type] || ''
})
const userTagType = computed(() => {
  const map = { guest: 'info', user: '', admin: 'warning', top: 'danger' }
  return map[user.value?.user_type] || 'info'
})

function getUserTypeLabel(type) {
  return { guest: '游客', user: '正式', admin: '管理员', top: 'TOP' }[type] || type
}
function getUserTagType(type) {
  return { guest: 'info', user: '', admin: 'warning', top: 'danger' }[type] || 'info'
}
function formatDate(dt) {
  if (!dt) return '-'
  return new Date(dt).toLocaleString('zh-CN')
}

function formatDuration(seconds) {
  if (!seconds || seconds < 0) return '-'
  const h = Math.floor(seconds / 3600)
  const m = Math.floor((seconds % 3600) / 60)
  if (h > 0) return `${h}小时${m}分钟`
  return `${m}分钟`
}

// === 配额 ===
const quotaInfo = ref(null)
const showPhoneBinding = computed(() => {
  return user.value && user.value.user_type !== 'top' && user.value.user_type !== 'guest'
    && !user.value.phone_verified
})

async function loadQuota() {
  try {
    quotaInfo.value = await api.get('/user/quota')
  } catch {
    quotaInfo.value = null
  }
}

// === 手机号绑定 ===
const phoneForm = ref({ phone: '', smsCode: '' })
const phoneBindLoading = ref(false)
const phoneSmsCountdown = ref(0)

function startCountdown(ref) {
  ref.value = 60
  const timer = setInterval(() => {
    ref.value--
    if (ref.value <= 0) clearInterval(timer)
  }, 1000)
}

async function handleSendBindSms() {
  const phone = phoneForm.value.phone
  if (!phone || !/^1\d{10}$/.test(phone)) {
    ElMessage.warning('请输入正确的手机号')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  try {
    await sendSmsCode(phone, captchaParam)
    ElMessage.success('验证码已发送')
    startCountdown(phoneSmsCountdown)
  } catch (e) {
    if (e.message && e.message.includes('60秒')) {
      startCountdown(phoneSmsCountdown)
    }
    ElMessage.error(e.message || '发送失败')
  }
}

async function handleBindPhone() {
  if (!phoneForm.value.phone || !phoneForm.value.smsCode) {
    ElMessage.warning('请输入手机号和验证码')
    return
  }
  phoneBindLoading.value = true
  try {
    await bindPhone(phoneForm.value.phone, phoneForm.value.smsCode)
    ElMessage.success('手机号绑定成功')
    phoneForm.value = { phone: '', smsCode: '' }
  } catch (e) {
    ElMessage.error(e.message || '绑定失败')
  } finally {
    phoneBindLoading.value = false
  }
}

// === 游客转正 ===
const upgradeForm = ref({ username: '', display_name: '', password: '', phone: '', smsCode: '' })
const upgradeLoading = ref(false)
const upgradeSmsCountdown = ref(0)

async function handleUpgradeSendSms() {
  const phone = upgradeForm.value.phone
  if (!phone || !/^1\d{10}$/.test(phone)) {
    ElMessage.warning('请输入正确的手机号')
    return
  }
  let captchaParam = ''
  try { captchaParam = await showCaptcha() } catch { return }
  try {
    await sendSmsCode(phone, captchaParam)
    ElMessage.success('验证码已发送')
    startCountdown(upgradeSmsCountdown)
  } catch (e) {
    if (e.message && e.message.includes('60秒')) {
      startCountdown(upgradeSmsCountdown)
    }
    ElMessage.error(e.message || '发送失败')
  }
}

async function handleUpgrade() {
  const f = upgradeForm.value
  if (!f.username || !f.display_name || !f.password) {
    ElMessage.warning('请填写完整信息')
    return
  }
  upgradeLoading.value = true
  try {
    await api.put('/user/upgrade', {
      username: f.username,
      display_name: f.display_name,
      password: f.password,
      phone: f.phone,
      sms_code: f.smsCode,
    })
    ElMessage.success('升级成功')
    await fetchCurrentUser()
  } catch (e) {
    ElMessage.error(e.message || '升级失败')
  } finally {
    upgradeLoading.value = false
  }
}

// === 修改显示名 ===
const displayNameForm = ref({ display_name: '' })
const dnLoading = ref(false)

async function handleChangeDisplayName() {
  if (!displayNameForm.value.display_name) {
    ElMessage.warning('请输入显示名')
    return
  }
  dnLoading.value = true
  try {
    await api.put('/user/display-name', displayNameForm.value)
    ElMessage.success('修改成功')
    await fetchCurrentUser()
  } catch (e) {
    ElMessage.error(e.message || '修改失败')
  } finally {
    dnLoading.value = false
  }
}

// === 修改密码 ===
const passwordForm = ref({ old_password: '', new_password: '' })
const pwLoading = ref(false)

async function handleChangePassword() {
  if (!passwordForm.value.old_password || !passwordForm.value.new_password) {
    ElMessage.warning('请填写原密码和新密码')
    return
  }
  pwLoading.value = true
  try {
    await api.put('/user/password', passwordForm.value)
    ElMessage.success('密码修改成功')
    passwordForm.value = { old_password: '', new_password: '' }
  } catch (e) {
    ElMessage.error(e.message || '修改失败')
  } finally {
    pwLoading.value = false
  }
}

// === 用户管理 ===
const userList = ref([])
const userListLoading = ref(false)
const userTotal = ref(0)
const userPage = ref(1)
const userPageSize = 20

async function loadUserList() {
  if (!isAdmin.value) return
  userListLoading.value = true
  try {
    const data = await api.get('/user/list', {
      params: { page: userPage.value, page_size: userPageSize }
    })
    userList.value = data.items
    userTotal.value = data.total
  } catch (e) {
    ElMessage.error('加载用户列表失败')
  } finally {
    userListLoading.value = false
  }
}

async function handleToggleStatus(row) {
  const newStatus = row.status === 'active' ? 'disabled' : 'active'
  const action = newStatus === 'disabled' ? '禁用' : '启用'
  try {
    await ElMessageBox.confirm(`确定要${action}用户 "${row.display_name || row.username}" 吗？`, '确认', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: '',
    })
    await api.put('/user/status', { user_no: row.user_no, status: newStatus })
    ElMessage.success(`已${action}`)
    loadUserList()
  } catch {
    // 取消
  }
}

async function handleToggleAdmin(row) {
  const newType = row.user_type === 'admin' ? 'user' : 'admin'
  const action = newType === 'admin' ? '设为管理员' : '取消管理员'
  try {
    await ElMessageBox.confirm(`确定要${action} "${row.display_name || row.username}" 吗？`, '确认', {
      confirmButtonText: '确定',
      cancelButtonText: '取消',
      type: '',
    })
    await api.put('/user/type', { user_no: row.user_no, user_type: newType })
    ElMessage.success(`已${action}`)
    loadUserList()
  } catch {
    // 取消
  }
}

onMounted(() => {
  loadQuota()
  if (isAdmin.value) {
    loadUserList()
  }
})
</script>

<style scoped>
.profile-page {
  max-width: 900px;
  margin: 0 auto;
}

.profile-content {
  margin-top: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.info-card {
  background: rgba(30,30,30,0.45);
  backdrop-filter: blur(20px);
  -webkit-backdrop-filter: blur(20px);
  border: 1px solid rgba(255,255,255,0.08);
  border-radius: var(--y2w-r-md);
  padding: 20px;
  box-shadow: 0 4px 24px rgba(0,0,0,0.15);
}

.card-title {
  font-size: 15px;
  font-weight: 600;
  color: var(--y2w-text-h);
  margin-bottom: 14px;
}

.card-desc {
  font-size: 13px;
  color: var(--y2w-text-muted);
  margin-bottom: 14px;
}

.info-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
  gap: 12px;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.info-label {
  font-size: 12px;
  color: var(--y2w-text-muted);
}
.info-value {
  font-size: 14px;
  color: var(--y2w-text-h);
}

.form-grid {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-width: 400px;
}

.action-btn {
  width: 100%;
  height: 38px;
  background: rgba(42,219,92,0.2);
  backdrop-filter: blur(12px);
  -webkit-backdrop-filter: blur(12px);
  border: 1px solid rgba(42,219,92,0.35);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-green);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  box-shadow: 0 0 12px rgba(42,219,92,0.06);
}
.action-btn:hover:not(:disabled) {
  background: rgba(42,219,92,0.32);
  border-color: rgba(42,219,92,0.5);
  color: #fff;
  box-shadow: 0 0 16px rgba(42,219,92,0.12);
}
.action-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.status-text {
  color: var(--y2w-text);
}

/* 类型标签 - 收缩到文字宽度 */
.info-item .el-tag {
  width: fit-content !important;
}

/* 表格操作按钮 - 与HomeView删除按钮一致 */
.tbl-action-btn {
  font-size: 12px !important;
  font-weight: 500 !important;
  background: rgba(255,255,255,0.06) !important;
  border-color: rgba(255,255,255,0.1) !important;
  color: var(--y2w-text-muted) !important;
}
.tbl-action-btn:hover {
  background: rgba(255,255,255,0.1) !important;
  border-color: rgba(255,255,255,0.15) !important;
  color: var(--y2w-text) !important;
}
.tbl-action-btn-danger:hover {
  background: rgba(245,108,108,0.1) !important;
  border-color: rgba(245,108,108,0.25) !important;
  color: #f56c6c !important;
}

.pagination-row {
  display: flex;
  justify-content: center;
  margin-top: 14px;
}

/* 配额 */
.quota-row { display: flex; gap: 24px; }
.quota-item { display: flex; flex-direction: column; gap: 2px; }
.quota-label { font-size: 12px; color: var(--y2w-text-muted); }
.quota-val { font-size: 16px; font-weight: 600; color: var(--y2w-text-h); }

/* 短信验证码 */
.sms-code-row { display: flex; gap: 8px; }
.sms-code-row .el-input { flex: 1; }
.captcha-btn-2 {
  white-space: nowrap;
  padding: 0 14px;
  min-width: 90px;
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
.captcha-btn-2:hover:not(:disabled) { border-color: rgba(42,219,92,0.3); background: rgba(42,219,92,0.08); }
.captcha-btn-2:disabled { opacity: 0.5; cursor: not-allowed; }
</style>
