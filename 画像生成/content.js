// content.js - DOM監視およびinjected.jsからの通知をbackgroundへ転送

(function () {
  const localSet = new Set();

  function reportImage(dataUri) {
    if (!dataUri || typeof dataUri !== 'string') return;
    if (!dataUri.startsWith('data:image/jpeg')) return;

    const cleanUri = dataUri.trim().replace(/[\r\n]/g, '');
    if (localSet.has(cleanUri)) return;
    localSet.add(cleanUri);

    try {
      chrome.runtime.sendMessage({
        action: 'addImage',
        dataUri: cleanUri
      }).catch(() => {});
    } catch (e) {}
  }

  function reportImages(list) {
    if (!Array.isArray(list) || list.length === 0) return;
    const newItems = [];
    list.forEach(uri => {
      if (uri && uri.startsWith('data:image/jpeg')) {
        const clean = uri.trim().replace(/[\r\n]/g, '');
        if (!localSet.has(clean)) {
          localSet.add(clean);
          newItems.push(clean);
        }
      }
    });

    if (newItems.length > 0) {
      try {
        chrome.runtime.sendMessage({
          action: 'addImages',
          images: newItems
        }).catch(() => {});
      } catch (e) {}
    }
  }

  // injected.js からの postMessage 待受
  window.addEventListener('message', (event) => {
    if (event.source !== window || !event.data) return;
    if (event.data.source === 'data-uri-stitcher-injected') {
      if (Array.isArray(event.data.images)) {
        reportImages(event.data.images);
      }
    }
  });

  // DOM要素のスキャン
  function scanElement(el) {
    if (!el || el.nodeType !== Node.ELEMENT_NODE) return;

    if (el.tagName === 'IMG') {
      const src = el.currentSrc || el.src || el.getAttribute('src');
      if (src && src.startsWith('data:image/jpeg')) {
        reportImage(src);
      }
      for (const attr of el.attributes) {
        if (attr.value && attr.value.startsWith('data:image/jpeg')) {
          reportImage(attr.value);
        }
      }
    }

    // picture / source タグ
    if (el.tagName === 'SOURCE') {
      const srcset = el.srcset || el.getAttribute('srcset');
      if (srcset && srcset.includes('data:image/jpeg')) {
        const matches = srcset.match(/data:image\/jpeg;base64,[A-Za-z0-9+/=]+/g);
        if (matches) reportImages(matches);
      }
    }

    // インラインCSS
    const inlineStyle = el.getAttribute('style');
    if (inlineStyle && inlineStyle.includes('data:image/jpeg')) {
      const matches = inlineStyle.match(/data:image\/jpeg;base64,[A-Za-z0-9+/=]+/g);
      if (matches) reportImages(matches);
    }

    const children = el.querySelectorAll ? el.querySelectorAll('img, source, [style*="data:image/jpeg"]') : [];
    children.forEach(c => scanElement(c));
  }

  function scanAll() {
    scanElement(document.documentElement || document.body);
  }

  // MutationObserver で動的追加を監視
  const observer = new MutationObserver((mutations) => {
    for (const m of mutations) {
      if (m.type === 'childList') {
        m.addedNodes.forEach(node => {
          if (node.nodeType === Node.ELEMENT_NODE) scanElement(node);
        });
      } else if (m.type === 'attributes') {
        const val = m.target.getAttribute(m.attributeName);
        if (val && typeof val === 'string' && val.includes('data:image/jpeg')) {
          const matches = val.match(/data:image\/jpeg;base64,[A-Za-z0-9+/=]+/g);
          if (matches) reportImages(matches);
        }
      }
    }
  });

  observer.observe(document.documentElement || document, {
    childList: true,
    subtree: true,
    attributes: true,
    attributeFilter: ['src', 'srcset', 'style', 'data-src', 'data-original']
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', scanAll);
  } else {
    scanAll();
  }

  // 再スキャン要請への応答
  chrome.runtime.onMessage.addListener((request, sender, sendResponse) => {
    if (request.action === 'triggerDomScan') {
      scanAll();
      sendResponse({ status: 'scanned' });
    }
    return true;
  });
})();
