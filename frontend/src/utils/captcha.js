/**
 * 阿里云验证码2.0 工具
 *
 * initAliyunCaptcha 只在 loadCaptchaConfig() 中调用一次，绑定到隐藏按钮。
 * showCaptcha() 每次只触发按钮点击，避免重复初始化导致首次失败。
 */
let _cfg = null
let _sdkReady = null    // SDK 脚本加载完成
let _captchaReady = null // SDK + 配置都就绪，initAliyunCaptcha 已调用
let _resolve = null     // 当前 showCaptcha 的 resolve（闭包复用）

const BTN_ID = '_y2w_captcha_btn'
const TIMEOUT_MS = 30000

// 模块加载时立即开始加载 SDK 脚本
_sdkReady = new Promise((resolve) => {
  if (typeof window.initAliyunCaptcha !== 'undefined') {
    resolve()
    return
  }
  const s = document.createElement('script')
  s.src = 'https://o.alicdn.com/captcha-frontend/aliyunCaptcha/AliyunCaptcha.js'
  s.onload = () => resolve()
  s.onerror = () => resolve()
  document.head.appendChild(s)
})

/**
 * 加载验证码配置并一次性初始化 SDK。
 * 由 App.vue onMounted 调用，必须 await 以确保 _captchaReady 就绪。
 */
export async function loadCaptchaConfig() {
  try {
    const api = (await import('./api')).default
    _cfg = await api.get('/auth/captcha')
    if (_cfg.app_key && !_cfg.disabled) {
      window.AliyunCaptchaConfig = { region: 'cn', prefix: _cfg.app_key }
    }
    await _sdkReady
  } catch {
    _cfg = { disabled: true }
  }

  if (!_cfg || _cfg.disabled) {
    _captchaReady = Promise.resolve()
    return
  }

  _captchaReady = new Promise((resolve) => {
    // 确保隐藏按钮存在
    let btn = document.getElementById(BTN_ID)
    if (!btn) {
      btn = document.createElement('button')
      btn.id = BTN_ID
      btn.style.display = 'none'
      document.body.appendChild(btn)
    }

    window.initAliyunCaptcha({
      SceneId: _cfg.scene_id,
      prefix: _cfg.app_key,
      mode: 'popup',
      language: 'cn',
      button: '#' + BTN_ID,
      captchaVerifyCallback(param) {
        _resolve?.(param)
        _resolve = null
        return new Promise((r) => r({ captchaResult: true }))
      },
      // 用户关闭弹窗（点 X 或遮罩）时清理 pending promise
      closeCallback() {
        setTimeout(() => {
          if (_resolve) {
            const r = _resolve
            _resolve = null
            r('') // 关闭返回空串，由调用方判断是否继续
          }
        }, 500)
      },
    })

    // SDK 初始化完成后标记就绪
    resolve()
  })
}

/**
 * 触发验证码弹窗，返回 captchaVerifyParam（成功）或空串（关闭/降级）。
 * 调用方需 await 并判断返回值是否为空。
 */
export async function showCaptcha() {
  if (!_cfg || _cfg.disabled) return ''
  await _captchaReady

  return new Promise((resolve, reject) => {
    _resolve = resolve

    // 触发按钮点击，弹出验证码
    document.getElementById(BTN_ID)?.click()

    // 超时保底：防止 SDK 异常导致 Promise 永远 hang
    setTimeout(() => {
      if (_resolve === resolve) {
        _resolve = null
        reject(new Error('验证码超时'))
      }
    }, TIMEOUT_MS)
  })
}
