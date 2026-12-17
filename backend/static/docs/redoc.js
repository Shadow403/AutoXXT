(function () {
  var container = document.getElementById('redoc-container');
  var FONT = '-apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif';
  var MONO = 'Consolas, "SFMono-Regular", Menlo, monospace';

  function buildTheme(theme) {
        var dark = theme === 'dark';
        var colors = dark ? {
          primary: { main: '#818cf8', light: '#a5b4fc', dark: '#6366f1', contrastText: '#0b1020' },
          success: { main: '#34d399', light: '#6ee7b7', dark: '#059669', contrastText: '#052e16' },
          warning: { main: '#fbbf24', light: '#fde68a', dark: '#d97706', contrastText: '#422006' },
          error: { main: '#fca5a5', light: '#fecaca', dark: '#ef4444', contrastText: '#450a0a' },
          gray: { 50: '#1b2230', 100: '#232d3d' },
          text: { primary: '#e7ecf4', secondary: '#9fb0c6' },
          border: { dark: 'rgba(255,255,255,0.12)', light: '#0f141d' }
        } : {
          primary: { main: '#4f46e5', light: '#818cf8', dark: '#3730a3', contrastText: '#ffffff' },
          success: { main: '#16a34a', light: '#4ade80', dark: '#15803d', contrastText: '#ffffff' },
          warning: { main: '#d97706', light: '#fbbf24', dark: '#b45309', contrastText: '#ffffff' },
          error: { main: '#dc2626', light: '#f87171', dark: '#b91c1c', contrastText: '#ffffff' },
          gray: { 50: '#f8fafc', 100: '#f1f5f9' },
          text: { primary: '#0f172a', secondary: '#475569' },
          border: { dark: 'rgba(15,23,42,0.12)', light: '#ffffff' }
        };
        return {
          typography: {
            fontFamily: FONT,
            headings: { fontFamily: FONT, fontWeight: '600' },
            code: { fontFamily: MONO }
          },
          colors: colors,
          sidebar: dark ? {
            backgroundColor: '#111723',
            textColor: '#cbd5e1',
            activeTextColor: '#a5b4fc',
            arrow: { color: '#94a3b8' }
          } : {
            backgroundColor: '#ffffff',
            textColor: '#334155',
            activeTextColor: '#4f46e5',
            arrow: { color: '#64748b' }
          },
          rightPanel: dark ? {
            backgroundColor: '#0b1018',
            textColor: '#dbe4f0',
            servers: {
              overlay: { backgroundColor: '#111827', textColor: '#e7ecf4' },
              url: { backgroundColor: '#111827' }
            }
          } : {
            backgroundColor: '#111827',
            textColor: '#e5edf8',
            servers: {
              overlay: { backgroundColor: '#f8fafc', textColor: '#0f172a' },
              url: { backgroundColor: '#ffffff' }
            }
          },
          codeBlock: {
            backgroundColor: dark ? '#0b1018' : '#111827',
            borderRadius: '10px'
          }
        };
      }


  function render(theme) {
    container.innerHTML = '<div class="redoc-loading">正在加载 API 文档…</div>';
    try {
      Redoc.init('/api/openapi', {
        theme: buildTheme(theme),
        scrollYOffset: 70,
        hideDownloadButton: false,
        expandResponses: 'all'
      }, container);
    } catch (e) {
      container.innerHTML = '<div class="redoc-error">ReDoc 加载失败：' + String(e && e.message || e) + '</div>';
    }
  }

  render(DocsTheme.current());
  DocsTheme.bind();
  document.addEventListener('docs-theme-change', function (event) {
    render(event.detail);
  });

  // ---------- 页面内 Authorize 弹窗：不跳转 Swagger，Token 与 Swagger UI 共享 ----------
  var AUTH_TOKEN_KEY = 'xxt_docs_token';
  var AUTH_STORAGE_KEY = 'authorized';
  var authModal = document.getElementById('redoc-auth-modal');
  var authInput = document.getElementById('redoc-auth-input');
  var authState = document.getElementById('redoc-auth-state');
  var authLogout = document.getElementById('redoc-auth-logout');
  var BEARER_SCHEMA = {
    type: 'http',
    description: '统一登录鉴权：点击页面右上角 Authorize，填入登录接口返回的 data.token 即可；Swagger 会自动在请求头带上 Authorization: Bearer 前缀。',
    scheme: 'bearer',
    bearerFormat: 'Session Token'
  };

  function readAuthToken() {
    try {
      var token = localStorage.getItem(AUTH_TOKEN_KEY);
      if (token) return token;
      var saved = JSON.parse(localStorage.getItem(AUTH_STORAGE_KEY) || '{}') || {};
      if (saved.BearerAuth && saved.BearerAuth.value) return saved.BearerAuth.value;
    } catch (e) {}
    return '';
  }

  function writeAuthToken(token) {
    try {
      if (token) localStorage.setItem(AUTH_TOKEN_KEY, token);
      else localStorage.removeItem(AUTH_TOKEN_KEY);
      var saved = {};
      try { saved = JSON.parse(localStorage.getItem(AUTH_STORAGE_KEY) || '{}') || {}; } catch (e) { saved = {}; }
      if (token) {
        var existing = saved.BearerAuth || {};
        saved.BearerAuth = {
          name: 'BearerAuth',
          schema: existing.schema || BEARER_SCHEMA,
          value: token
        };
      } else if (saved.BearerAuth) {
        delete saved.BearerAuth;
      }
      if (Object.keys(saved).length) localStorage.setItem(AUTH_STORAGE_KEY, JSON.stringify(saved));
      else localStorage.removeItem(AUTH_STORAGE_KEY);
    } catch (e) {}
  }

  function refreshAuthState() {
    var token = readAuthToken();
    if (authState) {
      authState.textContent = token ? 'Authorized' : '未授权';
      authState.classList.toggle('is-authorized', Boolean(token));
    }
    if (authLogout) authLogout.hidden = !token;
  }

  function openAuthModal() {
    if (!authModal) return;
    if (authInput) authInput.value = readAuthToken();
    authModal.hidden = false;
    refreshAuthState();
    if (authInput) setTimeout(function () { authInput.focus(); }, 0);
  }

  function closeAuthModal() {
    if (authModal) authModal.hidden = true;
  }

  var authOpenButton = document.getElementById('docs-authorize');
  if (authOpenButton) authOpenButton.addEventListener('click', openAuthModal);
  var authX = document.getElementById('redoc-auth-x');
  if (authX) authX.addEventListener('click', closeAuthModal);
  var authClose = document.getElementById('redoc-auth-close');
  if (authClose) authClose.addEventListener('click', closeAuthModal);
  if (authModal) {
    authModal.addEventListener('click', function (event) {
      if (event.target === authModal) closeAuthModal();
    });
  }
  var authSave = document.getElementById('redoc-auth-save');
  if (authSave) {
    authSave.addEventListener('click', function () {
      var token = authInput ? String(authInput.value || '').trim() : '';
      if (!token) {
        if (authState) {
          authState.textContent = '请输入 token';
          authState.classList.remove('is-authorized');
        }
        if (authInput) authInput.focus();
        return;
      }
      writeAuthToken(token);
      refreshAuthState();
    });
  }
  if (authLogout) {
    authLogout.addEventListener('click', function () {
      writeAuthToken('');
      if (authInput) authInput.value = '';
      refreshAuthState();
    });
  }
  window.addEventListener('storage', function (event) {
    if ((event.key === AUTH_TOKEN_KEY || event.key === AUTH_STORAGE_KEY) && authModal && !authModal.hidden) {
      refreshAuthState();
    }
  });
  refreshAuthState();
})();
