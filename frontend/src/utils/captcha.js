/**
 * 阿里云验证码2.0 工具
 *
 * 使用 getInstance 回调获取验证码实例，通过 captcha.show() 直接弹出，
 * 避免按钮绑定时序问题。
 */
let _cfg = null
let _sdkPromise = null
let _captcha = null   // 验证码实例（由 getInstance 回调获取）
let _resolve = null   // 当前 showCaptcha 的 resolve

// 模块加载时立即开始加载 SDK，不等配置
_sdkPromise = new Promise((resolve) => {
  if (typeof window.initAliyunCaptcha !== 'undefined') {
    resolve()
    return
  }
  const s = document.createElement('script')
  s.src = 'https://o.alicdn.com/captcha-frontend/aliyunCaptcha/AliyunCaptcha.js'
  s.onload = () => { resolve() }
  s.onerror = () => resolve()
  document.head.appendChild(s)
})

export async function loadCaptchaConfig() {
  try {
    const api = (await import('./api')).default
    _cfg = await api.get('/auth/captcha')
    if (_cfg.app_key && !_cfg.disabled) {
      window.AliyunCaptchaConfig = { region: 'cn', prefix: _cfg.app_key }
    }
    // 确保 SDK 已加载
    await _sdkPromise
  } catch {
    _cfg = { disabled: true }
    return
  }

  if (!_cfg || _cfg.disabled) return

  // 预初始化：获取验证码实例，后续通过 captcha.show() 直接弹出
  // button 参数 SDK 要求合法，但实际通过 captcha.show() 触发，不依赖按钮
  const btnId = '_y2w_captcha_btn'
  if (!document.getElementById(btnId)) {
    const btn = document.createElement('button')
    btn.id = btnId
    btn.style.display = 'none'
    document.body.appendChild(btn)
  }

  window.initAliyunCaptcha({
    SceneId: _cfg.scene_id,
    prefix: _cfg.app_key,
    mode: 'popup',
    button: '#' + btnId,
    captchaVerifyCallback(captchaVerifyParam) {
      if (_resolve) {
        const r = _resolve
        _resolve = null
        r(captchaVerifyParam)
      }
      return new Promise((r) => r({ captchaResult: true }))
    },
    getInstance(instance) {
      _captcha = instance
    },
    language: 'cn',
  })
}

/**
 * 触发验证码弹窗，返回 captchaVerifyParam。
 */
export function showCaptcha() {
  if (!_cfg || _cfg.disabled) return Promise.resolve('')

  return new Promise(async (resolve, reject) => {
    // 等待 SDK 脚本加载完成
    await _sdkPromise

    // 如果预初始化还未完成（极端情况），需要初始化
    if (!_cfg || _cfg.disabled) {
      resolve('')
      return
    }

    _resolve = resolve

    if (_captcha) {
      // 已有实例，直接弹出
      _captcha.show()
    } else {
      // 实例还未获取到（预初始化正在进行），等 getInstance 回调
      // 初始化完成后 SDK 会自动弹出
    }

    // 超时兜底
    setTimeout(() => {
      if (_resolve === resolve) {
        _resolve = null
        reject(new Error('验证码超时'))
      }
    }, 3000)
  })
}
