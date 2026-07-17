/**
 * 阿里云验证码2.0 工具
 */
let _cfg = null
let _sdkLoaded = false

function loadSdk() {
  return new Promise((resolve) => {
    if (_sdkLoaded || typeof window.initAliyunCaptcha !== 'undefined') {
      _sdkLoaded = true
      resolve()
      return
    }
    const s = document.createElement('script')
    s.src = 'https://o.alicdn.com/captcha-frontend/aliyunCaptcha/AliyunCaptcha.js'
    s.onload = () => { _sdkLoaded = true; resolve() }
    s.onerror = () => resolve()
    document.head.appendChild(s)
  })
}

export async function loadCaptchaConfig() {
  try {
    const api = (await import('./api')).default
    _cfg = await api.get('/auth/captcha')
    if (_cfg.app_key && !_cfg.disabled) {
      window.AliyunCaptchaConfig = { region: 'cn', prefix: _cfg.app_key }
      await loadSdk()
    }
  } catch {
    _cfg = { disabled: true }
  }
}

export function showCaptcha() {
  if (!_cfg || _cfg.disabled) return Promise.resolve('')

  return new Promise((resolve) => {
    const id = '_y2w_captcha_btn'
    let btn = document.getElementById(id)
    if (!btn) {
      btn = document.createElement('button')
      btn.id = id
      btn.style.display = 'none'
      document.body.appendChild(btn)
    }

    window.initAliyunCaptcha({
      SceneId: _cfg.scene_id,
      prefix: _cfg.app_key,
      mode: 'popup',
      language: 'cn',
      button: '#' + id,
      captchaVerifyCallback(captchaVerifyParam) {
        resolve(captchaVerifyParam)
        return new Promise((r) => r({ captchaResult: true }))
      },
    })

    // 首次初始化较慢，给充足延迟
    setTimeout(() => document.getElementById(id)?.click(), 300)
  })
}
