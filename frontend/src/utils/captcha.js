/**
 * 阿里云验证码2.0 工具
 *
 * 修复首次加载点击无效的问题：
 * loadCaptchaConfig() 时预初始化 captcha 实例（SDK 资源缓存到本地），
 * showCaptcha() 时 reinit + click 即可，无需等待首次资源加载。
 */
let _cfg = null
let _sdkReady = null
let _captchaReady = false
const BTN_ID = '_y2w_captcha_btn'

// 模块加载时立即开始加载 SDK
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

export async function loadCaptchaConfig() {
  try {
    const api = (await import('./api')).default
    _cfg = await api.get('/auth/captcha')
    if (_cfg.app_key && !_cfg.disabled) {
      window.AliyunCaptchaConfig = { region: 'cn', prefix: _cfg.app_key }
    }
    await _sdkReady
    // 预初始化：加载 iframe 等资源到本地缓存，首次 showCaptcha 不再等待
    _preInitCaptcha()
  } catch {
    _cfg = { disabled: true }
  }
}

function _preInitCaptcha() {
  if (!_cfg || _cfg.disabled || _captchaReady) return

  let btn = document.getElementById(BTN_ID)
  if (!btn) {
    btn = document.createElement('button')
    btn.id = BTN_ID
    btn.style.display = 'none'
    document.body.appendChild(btn)
  }

  try {
    window.initAliyunCaptcha({
      SceneId: _cfg.scene_id,
      prefix: _cfg.app_key,
      mode: 'popup',
      language: 'cn',
      button: '#' + BTN_ID,
      captchaVerifyCallback() {
        return new Promise((r) => r({ captchaResult: true }))
      },
    })
    _captchaReady = true
  } catch {
    // 预初始化失败不影响后续 showCaptcha
  }
}

export function showCaptcha() {
  if (!_cfg || _cfg.disabled) return Promise.resolve('')

  return new Promise(async (resolve) => {
    await _sdkReady

    let btn = document.getElementById(BTN_ID)
    if (!btn) {
      btn = document.createElement('button')
      btn.id = BTN_ID
      btn.style.display = 'none'
      document.body.appendChild(btn)
    }

    // reinit 绑定当前回调（SDK 资源已缓存，几乎无延迟）
    window.initAliyunCaptcha({
      SceneId: _cfg.scene_id,
      prefix: _cfg.app_key,
      mode: 'popup',
      language: 'cn',
      button: '#' + BTN_ID,
      captchaVerifyCallback(captchaVerifyParam) {
        resolve(captchaVerifyParam)
        return new Promise((r) => r({ captchaResult: true }))
      },
    })

    setTimeout(() => btn.click(), 100)
  })
}
