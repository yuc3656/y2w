<template>
  <div class="profile-page anim-fade-up">
    <el-page-header @back="$router.push('/')" class="anim-fade-up clean-back">
      <template #icon><el-icon><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5"/><path d="M12 19l-7-7 7-7"/></svg></el-icon></template>
      <template #content>
        <span class="page-title">个人主页</span>
      </template>
    </el-page-header>

    <div class="profile-content">
      <!-- 基本信息卡片 -->
      <el-card class="profile-card anim-fade-up">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none"><circle cx="12" cy="8" r="4" stroke="currentColor" stroke-width="2"/><path d="M4 21c0-4.4 3.6-8 8-8s8 3.6 8 8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
            </div>
            <span>基本信息</span>
          </div>
        </template>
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
      </el-card>

      <!-- 外观：与页眉的主题按钮共用 themeState，改哪边另一边立刻同步 -->
      <el-card class="profile-card anim-fade-up">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none"><path d="M4 20c0-2 1.5-3 3-3 1.6 0 2 1.2 2 2.2 0 1-.8 1.8-1.8 1.8H4z" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/><path d="M9.5 17.5 19 8a2.1 2.1 0 0 0-3-3l-9.5 9.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </div>
            <span>外观</span>
          </div>
        </template>
        <p class="card-desc">挑一套看着舒服的配色。选择会保存到账号，换设备登录同样生效。</p>
        <div class="theme-grid">
          <button
            v-for="t in THEMES"
            :key="t.id"
            type="button"
            class="theme-card"
            :class="{ 'is-active': themeState.current === t.id }"
            @click="setTheme(t.id)"
          >
            <span class="theme-card-preview" :style="{ background: t.swatch[0] }">
              <i class="tc-bar" :style="{ background: t.swatch[1] }"></i>
              <i class="tc-dot" :style="{ background: t.swatch[2] }"></i>
            </span>
            <span class="theme-card-name">{{ t.label }}</span>
            <span class="theme-card-desc">{{ t.desc }}</span>
            <el-icon v-if="themeState.current === t.id" class="theme-card-check"><Select /></el-icon>
          </button>
        </div>
      </el-card>

      <!-- 配额信息 -->
      <el-card class="profile-card anim-fade-up">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none"><rect x="3" y="3" width="18" height="18" rx="2" stroke="currentColor" stroke-width="2"/><path d="M3 9h18" stroke="currentColor" stroke-width="2"/><path d="M8 15h.01M12 15h.01M16 15h.01" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
            </div>
            <span>本月额度</span>
          </div>
        </template>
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
          <div v-if="quotaInfo?.reserved_seconds" class="quota-item">
            <span class="quota-label">任务预占</span>
            <span class="quota-val">{{ quotaInfo.reserved_seconds }} 秒</span>
          </div>
          <div class="quota-item">
            <span class="quota-label">剩余</span>
            <span class="quota-val" style="color: var(--y2w-green)">{{ formatDuration(quotaInfo?.remaining_seconds || 0) }}</span>
          </div>
        </div>
      </el-card>

      <!-- 游客转正 -->
      <el-card v-if="user?.user_type === 'guest'" class="profile-card anim-fade-up">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none"><path d="M7 17l5-5-5-5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M13 7h4v10h-4" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </div>
            <span>游客转正</span>
          </div>
        </template>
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
          <button class="form-submit-btn" @click="handleUpgrade" :disabled="upgradeLoading">
            {{ upgradeLoading ? '提交中...' : '确认转正' }}
          </button>
        </div>
      </el-card>

      <!-- 绑定手机号 -->
      <el-card v-if="showPhoneBinding" class="profile-card anim-fade-up">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none"><rect x="6" y="2" width="12" height="20" rx="2" stroke="currentColor" stroke-width="2"/><path d="M12 18h.01" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
            </div>
            <span>绑定手机号</span>
          </div>
        </template>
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
          <button class="form-submit-btn" @click="handleBindPhone" :disabled="phoneBindLoading">
            {{ phoneBindLoading ? '绑定中...' : '确认绑定' }}
          </button>
        </div>
      </el-card>

      <!-- 修改显示名 -->
      <el-card v-if="user?.user_type !== 'guest'" class="profile-card anim-fade-up">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/><path d="M18.5 2.5a2.12 2.12 0 013 3L12 15l-4 1 1-4 9.5-9.5z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </div>
            <span>修改显示名</span>
          </div>
        </template>
        <div class="form-grid">
          <el-input v-model="displayNameForm.display_name" placeholder="新的显示名" size="large" />
          <button class="form-submit-btn" @click="handleChangeDisplayName" :disabled="dnLoading">
            {{ dnLoading ? '修改中...' : '修改' }}
          </button>
        </div>
      </el-card>

      <!-- 修改密码 -->
      <el-card v-if="user?.user_type !== 'guest'" class="profile-card anim-fade-up">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none"><rect x="5" y="11" width="14" height="10" rx="2" stroke="currentColor" stroke-width="2"/><path d="M8 11V7a4 4 0 118 0v4" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="12" cy="16" r="1" fill="currentColor"/></svg>
            </div>
            <span>修改密码</span>
          </div>
        </template>
        <div class="form-grid">
          <el-input v-model="passwordForm.old_password" type="password" placeholder="原密码" size="large" show-password />
          <el-input v-model="passwordForm.new_password" type="password" placeholder="新密码（6-20位）" size="large" show-password />
          <button class="form-submit-btn" @click="handleChangePassword" :disabled="pwLoading">
            {{ pwLoading ? '修改中...' : '修改密码' }}
          </button>
        </div>
      </el-card>

      <!-- 管理员/TOP: 用户管理 Tab -->
      <el-card v-if="isAdmin" class="profile-card anim-fade-up">
        <template #header>
          <div class="card-header">
            <div class="card-header-icon">
              <svg viewBox="0 0 24 24" width="16" height="16" fill="none"><circle cx="9" cy="7" r="4" stroke="currentColor" stroke-width="2"/><path d="M3 20c0-3.3 2.7-6 6-6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/><circle cx="17" cy="9" r="3" stroke="currentColor" stroke-width="2"/><path d="M13 17c0-2.8 2.2-5 5-5" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>
            </div>
            <span>用户管理</span>
          </div>
        </template>
        <el-table :data="userList" stripe v-loading="userListLoading" class="dark-table" row-key="user_no" style="width: 100%">
          <el-table-column prop="user_no" label="编号" width="70" align="center" header-align="center" />
          <el-table-column prop="display_name" label="姓名" min-width="90" align="center" header-align="center" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="cell-text">{{ row.display_name || '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="username" label="账号" min-width="100" align="center" header-align="center" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="cell-text">{{ row.username }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="phone" label="手机号" min-width="120" align="center" header-align="center">
            <template #default="{ row }">
              <span class="cell-text">{{ row.phone || '-' }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="user_type" label="类型" width="80" align="center" header-align="center">
            <template #default="{ row }">
              <el-tag :type="getUserTagType(row.user_type)" size="small" effect="dark" round>
                {{ getUserTypeLabel(row.user_type) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="65" align="center" header-align="center">
            <template #default="{ row }">
              <span class="cell-text">{{ row.status === 'active' ? '正常' : '禁用' }}</span>
            </template>
          </el-table-column>
          <el-table-column label="总额度" width="95" align="center" header-align="center">
            <template #default="{ row }">
              <span class="mono-text">{{ row.quota_unlimited ? '无限制' : formatDuration(row.monthly_limit_seconds) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="已使用" width="95" align="center" header-align="center">
            <template #default="{ row }">
              <span class="mono-text">{{ row.quota_unlimited ? '-' : formatDuration(row.used_seconds) }}</span>
            </template>
          </el-table-column>
          <el-table-column prop="last_login_at" label="最后登录" min-width="150" align="center" header-align="center" show-overflow-tooltip>
            <template #default="{ row }">
              <span class="mono-text">{{ formatDate(row.last_login_at) }}</span>
            </template>
          </el-table-column>
          <el-table-column label="操作" :width="isTopUser ? 240 : 145" fixed="right" header-align="center">
            <template #default="{ row }">
              <template v-if="row.user_type !== 'top'">
                <div class="action-btns">
                  <el-popconfirm :title="`确定${row.status === 'active' ? '禁用' : '启用'}该用户？`" @confirm="handleToggleStatus(row)">
                    <template #reference>
                      <el-button
                        size="small"
                        class="action-btn action-btn-cancel"
                      >{{ row.status === 'active' ? '禁用' : '启用' }}</el-button>
                    </template>
                  </el-popconfirm>
                  <el-button
                    v-if="isTopUser"
                    size="small"
                    class="action-btn"
                    @click="handleToggleAdmin(row)"
                  >{{ row.user_type === 'admin' ? '取消管理员' : '设为管理员' }}</el-button>
                  <el-button
                    size="small"
                    class="action-btn"
                    @click="openQuotaDialog(row, $event)"
                  >编辑额度</el-button>
                </div>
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

        <!-- 编辑额度弹窗（从按钮位置呼出） -->
        <el-popover
          :visible="quotaDialogVisible"
          trigger="manual"
          :virtual-ref="popoverTriggerRef"
          virtual-triggering
          placement="left"
          :width="240"
          title="编辑额度"
          :popper-style="{ padding: '10px 12px' }"
          @hide="quotaDialogVisible = false"
        >
          <div class="quota-dialog-content">
            <div class="quota-dialog-user">
              {{ quotaForm.display_name }}（{{ quotaForm.user_no }}）
            </div>
            <div class="quota-dialog-field">
              <label>总额度（分钟）</label>
              <el-input-number
                v-model="quotaForm.monthly_limit_minutes"
                :min="0"
                :step="30"
                size="small"
                controls-position="right"
                style="width: 100%"
              />
              <span class="quota-hint">{{ formatDuration(quotaForm.monthly_limit_minutes * 60) }}</span>
            </div>
            <div class="quota-dialog-field">
              <label>已使用（分钟）</label>
              <el-input-number
                v-model="quotaForm.used_minutes"
                :min="0"
                :step="1"
                size="small"
                controls-position="right"
                style="width: 100%"
              />
              <span class="quota-hint">{{ formatDuration(quotaForm.used_minutes * 60) }}</span>
            </div>
            <div class="quota-dialog-footer">
              <el-button class="action-btn action-btn-cancel" size="small" @click="quotaDialogVisible = false">取消</el-button>
              <el-button class="action-btn action-btn-retry" size="small" @click="submitQuota" :loading="quotaSubmitting">确认</el-button>
            </div>
          </div>
        </el-popover>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { Select } from '@element-plus/icons-vue'
import { ref, computed, onMounted, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import api from '../utils/api'
import { authState, fetchCurrentUser, isAdmin as isAdminFn, isTop as isTopFn, sendSmsCode, bindPhone } from '../utils/auth'
import { showCaptcha } from '../utils/captcha'
import { THEMES, themeState, setTheme } from '../utils/theme'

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
    await api.put('/user/status', { user_no: row.user_no, status: newStatus })
    ElMessage.success(`已${action}`)
    loadUserList()
  } catch (e) {
    ElMessage.error(e.message || '操作失败')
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

// === 编辑额度 ===
const quotaDialogVisible = ref(false)
const quotaSubmitting = ref(false)
const popoverTriggerRef = ref(null)
const quotaForm = ref({
  user_no: 0,
  display_name: '',
  monthly_limit_minutes: 0,
  used_minutes: 0,
})

function openQuotaDialog(row, event) {
  popoverTriggerRef.value = event.currentTarget
  quotaForm.value = {
    user_no: row.user_no,
    display_name: row.display_name || row.username,
    monthly_limit_minutes: row.monthly_limit_seconds ? Math.round(row.monthly_limit_seconds / 60) : 0,
    used_minutes: row.used_seconds ? Math.round(row.used_seconds / 60) : 0,
  }
  quotaDialogVisible.value = true
}

async function submitQuota() {
  quotaSubmitting.value = true
  try {
    await api.put('/user/quota/reset', {
      user_no: quotaForm.value.user_no,
      monthly_limit_seconds: quotaForm.value.monthly_limit_minutes * 60,
      used_seconds: quotaForm.value.used_minutes * 60,
    })
    ElMessage.success('配额已更新')
    quotaDialogVisible.value = false
    loadUserList()
  } catch (e) {
    ElMessage.error(e.message || '更新失败')
  } finally {
    quotaSubmitting.value = false
  }
}

onMounted(() => {
  loadQuota()
  nextTick(() => { document.querySelectorAll('.clean-back .el-page-header__back').forEach(el => { el.removeAttribute('role'); el.removeAttribute('tabindex'); }) })
  if (isAdmin.value) {
    loadUserList()
  }
})
</script>

<style scoped>
.profile-page {
  margin: 0 auto;
}

.page-title { font-size: 18px; font-weight: 700; color: var(--y2w-text-h); letter-spacing: 0.02em; }

.profile-content {
  margin-top: 20px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.card-header {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 14px;
  font-weight: 600;
  color: var(--y2w-text-h);
  letter-spacing: 0.02em;
}

.card-header-icon {
  width: 22px;
  height: 22px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--y2w-green);
}

.card-desc {
  font-size: 13px;
  color: var(--y2w-text-muted);
  margin-bottom: 14px;
}

/* ---- 外观选择 ---- */
.theme-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 10px;
}
.theme-card {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px;
  text-align: left;
  color: var(--y2w-text);
  background: var(--y2w-bg-2);
  border: 1px solid var(--y2w-border-soft);
  border-radius: var(--y2w-r-md);
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.theme-card:hover {
  border-color: var(--y2w-green-border);
  background: var(--y2w-bg-4);
}
.theme-card.is-active {
  border-color: var(--y2w-green);
  background: var(--y2w-green-surface-soft);
}
/* 预览小样：一个缩微的界面 —— 底色铺满，卡片条压在下方，品牌色做一个圆点 */
.theme-card-preview {
  position: relative;
  display: block;
  height: 46px;
  margin-bottom: 6px;
  border: 1px solid var(--y2w-border);
  border-radius: var(--y2w-r-sm);
  overflow: hidden;
}
.tc-bar {
  position: absolute;
  left: 8px;
  right: 8px;
  bottom: 8px;
  height: 12px;
  border-radius: 3px;
}
.tc-dot {
  position: absolute;
  top: 8px;
  right: 8px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
}
.theme-card-name { font-size: 13px; font-weight: 600; }
.theme-card-desc { font-size: 11px; line-height: 1.4; color: var(--y2w-text-muted); }
/* 放在小样左上角：右上角被品牌色圆点占了，放一起会重叠 */
.theme-card-check {
  position: absolute;
  top: 12px;
  left: 12px;
  color: var(--y2w-green);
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

.form-submit-btn {
  width: 100%;
  height: 38px;
  background: var(--y2w-green-muted);
  border: 1px solid var(--y2w-green-border-strong);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-green);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
  box-shadow: 0 0 8px var(--y2w-green-glow), inset 0 1px 0 var(--y2w-deco-1);
}
.form-submit-btn:hover:not(:disabled) {
  background: var(--y2w-green-surface-hover);
  border-color: var(--y2w-green-border-active);
  color: var(--y2w-text-h);
  box-shadow: 0 0 16px var(--y2w-green-glow-mid);
}
.form-submit-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

/* 类型标签 - 收缩到文字宽度 */
.info-item .el-tag {
  width: fit-content !important;
}

.pagination-row {
  display: flex;
  justify-content: center;
  margin-top: 14px;
}

.cell-text { font-size: 13px; color: var(--y2w-text); }

/* 配额 */
.quota-row { display: flex; justify-content: space-between; max-width: 500px; }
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
  background: var(--y2w-bg-3);
  border: 1px solid var(--y2w-glass-border);
  border-radius: var(--y2w-r-sm);
  color: var(--y2w-green);
  font-size: 13px;
  font-weight: 500;
  cursor: pointer;
  transition: all var(--y2w-duration) var(--y2w-ease);
}
.captcha-btn-2:hover:not(:disabled) { border-color: var(--y2w-green-border-strong); background: var(--y2w-green-surface-soft); }
.captcha-btn-2:disabled { opacity: 0.5; cursor: not-allowed; }

/* 编辑额度弹窗 */
.quota-dialog-content {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.quota-dialog-user {
  font-size: 12px;
  color: var(--y2w-text-muted);
}
.quota-dialog-field {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.quota-dialog-field label {
  font-size: 12px;
  color: var(--y2w-text-muted);
}
.quota-hint {
  font-size: 11px;
  color: var(--y2w-text-muted);
}
.quota-dialog-footer {
  display: flex;
  justify-content: flex-end;
  gap: 6px;
  margin-top: 8px;
}
</style>

<!-- 非 scoped: el-popover teleport 到 body 后 scoped 样式无法穿透 -->
<style>
.quota-dialog-content .el-input-number__increase,
.quota-dialog-content .el-input-number__decrease {
  background: var(--y2w-bg-4) !important;
  border-color: var(--y2w-glass-border) !important;
  color: var(--y2w-text-muted, var(--y2w-text-muted)) !important;
}
.quota-dialog-content .el-input-number__increase {
  border-bottom: 1px solid var(--y2w-border-dark) !important;
}
.quota-dialog-content .el-input-number__decrease {
  border-top: 1px solid var(--y2w-glass-border) !important;
}
.quota-dialog-content .el-input-number__increase:hover,
.quota-dialog-content .el-input-number__decrease:hover {
  background: var(--y2w-bg-7) !important;
  color: var(--y2w-text-bright-2) !important;
}
</style>
