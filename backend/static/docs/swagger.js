(function () {
  DocsTheme.bind();
  function nativeAuthorizeButton() {
    return document.querySelector('.swagger-ui .btn.authorize');
  }
  function openNativeAuthorize() {
    var button = nativeAuthorizeButton();
    if (!button) return false;
    button.click();
    return true;
  }

  // 与 ReDoc 共享登录 Token：进入 Swagger 前同步到 Swagger 原生持久化授权结构
  var BEARER_SCHEMA = {
    type: 'http',
    description: '统一登录鉴权：点击页面右上角 Authorize，填入登录接口返回的 data.token 即可；Swagger 会自动在请求头带上 Authorization: Bearer 前缀。',
    scheme: 'bearer',
    bearerFormat: 'Session Token'
  };
  function readSharedToken() {
    try {
      var token = localStorage.getItem('xxt_docs_token');
      if (token) return token;
      var saved = JSON.parse(localStorage.getItem('authorized') || '{}') || {};
      if (saved.BearerAuth && saved.BearerAuth.value) return saved.BearerAuth.value;
    } catch (e) {}
    return '';
  }
  function preparePersistedAuthorization() {
    var token = readSharedToken();
    if (!token) return;
    try {
      var saved = {};
      try { saved = JSON.parse(localStorage.getItem('authorized') || '{}') || {}; } catch (e) { saved = {}; }
      var existing = saved.BearerAuth || {};
      saved.BearerAuth = {
        name: 'BearerAuth',
        schema: existing.schema || BEARER_SCHEMA,
        value: token
      };
      localStorage.setItem('authorized', JSON.stringify(saved));
    } catch (e) {}
  }
  preparePersistedAuthorization();

  SwaggerUIBundle({
    url: '/api/openapi',
    dom_id: '#swagger-ui',
    layout: 'BaseLayout',
    deepLinking: true,
    showExtensions: true,
    showCommonExtensions: true,
    persistAuthorization: true,
    displayRequestDuration: true,
    filter: true,
    docExpansion: 'list',
    defaultModelsExpandDepth: 1,
    oauth2RedirectUrl: window.location.origin + '/api/docs/oauth2-redirect',
    syntaxHighlight: { activated: true, theme: 'agate' },
    presets: [SwaggerUIBundle.presets.apis]
  });

  // 顶栏 Authorize 按钮：触发 Swagger 原生鉴权弹窗（不再显示原生 scheme 面板）
  var toolbarAuthorize = document.getElementById('docs-authorize');
  if (toolbarAuthorize) {
    toolbarAuthorize.addEventListener('click', function () {
      if (!openNativeAuthorize()) {
        var attempts = 0;
        var timer = setInterval(function () {
          attempts += 1;
          if (openNativeAuthorize() || attempts >= 50) clearInterval(timer);
        }, 100);
      }
    });
  }

  // Swagger 原生弹窗中授权 / 退出后，把 token 同步回 ReDoc 可读取的位置
  function mirrorSwaggerToken() {
    try {
      var saved = JSON.parse(localStorage.getItem('authorized') || '{}') || {};
      var token = saved.BearerAuth && saved.BearerAuth.value ? saved.BearerAuth.value : '';
      if (token) localStorage.setItem('xxt_docs_token', token);
      else localStorage.removeItem('xxt_docs_token');
    } catch (e) {}
  }
  mirrorSwaggerToken();
  setInterval(mirrorSwaggerToken, 1000);

  // 从 ReDoc 顶栏 Authorize 进入时自动打开鉴权框
  var params = new URLSearchParams(window.location.search);
  if (params.get('authorize') === '1') {
    var tries = 0;
    var autoTimer = setInterval(function () {
      tries += 1;
      if (openNativeAuthorize()) {
        clearInterval(autoTimer);
        if (window.history && window.history.replaceState) {
          window.history.replaceState(null, '', window.location.pathname + window.location.hash);
        }
      } else if (tries >= 80) {
        clearInterval(autoTimer);
      }
    }, 100);
  }
})();
