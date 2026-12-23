(function () {
  var root = document.documentElement;
  var KEY = 'xxt_api_docs_theme';

  function storedTheme() {
    try {
      var value = localStorage.getItem(KEY);
      return value === 'light' || value === 'dark' ? value : null;
    } catch (e) {
      return null;
    }
  }

  function apply(theme) {
    var next = theme === 'light' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    var label = document.getElementById('theme-label');
    var button = document.getElementById('theme-toggle');
    if (label) label.textContent = next === 'dark' ? '亮色' : '暗色';
    if (button) {
      var text = next === 'dark' ? '切换到亮色模式' : '切换到暗色模式';
      button.setAttribute('aria-label', text);
      button.setAttribute('title', text);
    }
  }

  // 默认暗色：只有用户手动切换并保存过才使用亮色
  apply(storedTheme() || 'dark');

  window.DocsTheme = {
    current: function () {
      return root.getAttribute('data-theme') === 'light' ? 'light' : 'dark';
    },
    apply: apply,
    bind: function () {
      var button = document.getElementById('theme-toggle');
      if (button && !button.getAttribute('data-bound')) {
        button.setAttribute('data-bound', '1');
        button.addEventListener('click', function () {
          var next = DocsTheme.current() === 'dark' ? 'light' : 'dark';
          apply(next);
          try { localStorage.setItem(KEY, next); } catch (e) {}
          document.dispatchEvent(new CustomEvent('docs-theme-change', { detail: next }));
        });
      }
      apply(DocsTheme.current());
    }
  };

  // 应用名称 / favicon 由后端品牌配置经 /api/app-info 解析；修改 backend/.env 的 APP_* 后刷新即可生效
  function applyDocsBranding(info) {
    if (!info) return;
    var name = info.name || 'AUTOXXT';
    var kind = root.getAttribute('data-doc') === 'redoc' ? 'ReDoc API 文档' : 'API 文档';
    document.title = name + ' - ' + kind;
    var brand = document.getElementById('docs-brand-name');
    if (brand) brand.textContent = name;
    var favicon = document.getElementById('docs-favicon');
    var faviconHref = info.docs_favicon || info.favicon;
    if (favicon && faviconHref) favicon.setAttribute('href', faviconHref);
  }

  function loadDocsBranding() {
    if (typeof fetch !== 'function') return;
    fetch('/api/app-info', { headers: { Accept: 'application/json' }, cache: 'no-store' })
      .then(function (response) { return response.ok ? response.json() : null; })
      .then(function (payload) {
        if (!payload) return;
        var info = payload && payload.data ? payload.data : payload;
        if (info && info.name) applyDocsBranding(info);
      })
      .catch(function () {});
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', loadDocsBranding);
  } else {
    loadDocsBranding();
  }
})();
