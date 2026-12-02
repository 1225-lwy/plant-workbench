/*
 * iOS 原生外壳的桥接脚本，由 WKWebView 在页面加载完成后注入。
 *
 * 它做三件事：
 *   1. 把页面里 "Blob + <a download>" 的导出流程接管过来，交给原生写文件并弹系统分享面板；
 *   2. 页面里的 toast 走原生气泡（可选，失败时页面自己还有一套）；
 *   3. 修掉一个 iOS 上的坑：<input type="file" accept="application/json"> 会让系统文件选择器
 *      把 .json 置灰，所以这里给非图片的文件输入去掉 accept，保证备份一定选得到。
 */
(function () {
  var messaging = window.webkit && window.webkit.messageHandlers
    ? window.webkit.messageHandlers.plantBridge
    : null;
  if (!messaging) { return; }
  if (window.__plantNativeShim) { return; }
  window.__plantNativeShim = true;

  var blobs = Object.create(null);

  try {
    var createObjectURL = URL.createObjectURL;
    URL.createObjectURL = function (blob) {
      var url = createObjectURL.call(URL, blob);
      try { blobs[url] = blob; } catch (e) {}
      return url;
    };
  } catch (e) {}

  function post(payload) {
    try { messaging.postMessage(payload); } catch (e) {}
  }

  function guardName(name) {
    var value = String(name == null ? '' : name).trim();
    if (!value) { value = 'plant-workbench-export.json'; }
    return value.replace(/[\\/:*?"<>|\r\n]/g, '_');
  }

  function blobToBase64(blob) {
    return new Promise(function (resolve, reject) {
      var reader = new FileReader();
      reader.onload = function () {
        var text = String(reader.result || '');
        var comma = text.indexOf(',');
        if (comma < 0) { reject(new Error('empty blob')); return; }
        resolve(text.substring(comma + 1));
      };
      reader.onerror = function () { reject(reader.error || new Error('read failed')); };
      reader.readAsDataURL(blob);
    });
  }

  function dataUrlToBase64(dataUrl) {
    var match = /^data:([^;,]*)((?:;[^,]*)*),([\s\S]*)$/.exec(dataUrl);
    if (!match) { return null; }
    var mime = match[1] || 'application/octet-stream';
    var flags = match[2] || '';
    var payload = match[3] || '';
    if (flags.indexOf('base64') >= 0) {
      return { mime: mime, base64: payload };
    }
    try {
      return { mime: mime, base64: btoa(unescape(encodeURIComponent(decodeURIComponent(payload)))) };
    } catch (e) {
      return null;
    }
  }

  var originalClick = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    try {
      var downloadName = this.getAttribute('download');
      var href = this.href || '';
      if (downloadName !== null) {
        if (href.indexOf('blob:') === 0) {
          var known = blobs[href];
          var pending = known ? Promise.resolve(known) : fetch(href).then(function (res) { return res.blob(); });
          pending.then(function (blob) {
            return blobToBase64(blob).then(function (base64) {
              post({
                action: 'saveFile',
                base64: base64,
                name: guardName(downloadName),
                mime: (blob && blob.type) ? blob.type : 'application/json'
              });
            });
          }).catch(function () {
            post({ action: 'toast', message: '导出失败，请重试' });
          });
          return;
        }
        if (href.indexOf('data:') === 0) {
          var parsed = dataUrlToBase64(href);
          if (parsed) {
            post({
              action: 'saveFile',
              base64: parsed.base64,
              name: guardName(downloadName),
              mime: parsed.mime
            });
            return;
          }
        }
      }
    } catch (e) {
      /* 落回浏览器默认行为 */
    }
    return originalClick.apply(this, arguments);
  };

  // 点击带 download 的普通链接时，也走原生导出
  document.addEventListener('click', function (event) {
    var link = event.target && event.target.closest ? event.target.closest('a[download]') : null;
    if (!link) { return; }
    var href = link.href || '';
    if (href.indexOf('blob:') !== 0 && href.indexOf('data:') !== 0) { return; }
    event.preventDefault();
    link.click();
  }, true);

  // 文件选择器：非图片输入去掉 accept，避免 iOS 把 .json 备份置灰
  function relaxFileInputs(scope) {
    var inputs = (scope || document).querySelectorAll('input[type="file"]');
    for (var i = 0; i < inputs.length; i++) {
      var input = inputs[i];
      var accept = (input.getAttribute('accept') || '').toLowerCase();
      if (accept.indexOf('image/') === -1 && input.hasAttribute('accept')) {
        input.removeAttribute('accept');
      }
    }
  }

  relaxFileInputs(document);
  try {
    new MutationObserver(function (records) {
      for (var i = 0; i < records.length; i++) {
        var added = records[i].addedNodes;
        for (var j = 0; j < added.length; j++) {
          if (added[j].nodeType === 1) { relaxFileInputs(added[j]); }
        }
      }
    }).observe(document.body, { childList: true, subtree: true });
  } catch (e) {}
})();
