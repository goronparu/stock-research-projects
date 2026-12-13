// injected.js - MAINワールド（ページのメインコンテキスト）で最速実行
(function () {
  const REGEX_DATA_JPEG = /data:image\/jpeg;base64,[A-Za-z0-9+/=]+/g;

  function notifyImage(uri) {
    if (!uri || typeof uri !== 'string') return;
    if (!uri.startsWith('data:image/jpeg')) return;
    window.postMessage({
      source: 'data-uri-stitcher-injected',
      images: [uri]
    }, '*');
  }

  function notifyImages(foundList) {
    if (!foundList || foundList.length === 0) return;
    window.postMessage({
      source: 'data-uri-stitcher-injected',
      images: foundList
    }, '*');
  }

  function extractDataUris(text) {
    if (typeof text !== 'string' || text.length < 30) return [];
    if (!text.includes('data:image/jpeg')) return [];
    const matches = text.match(REGEX_DATA_JPEG);
    return matches ? Array.from(new Set(matches)) : [];
  }

  // 1. HTMLImageElement.prototype.src の setter をフック (new Image() やオフスクリーン画像)
  try {
    const originalSrcDescriptor = Object.getOwnPropertyDescriptor(HTMLImageElement.prototype, 'src');
    if (originalSrcDescriptor && originalSrcDescriptor.set) {
      Object.defineProperty(HTMLImageElement.prototype, 'src', {
        set(value) {
          try {
            if (typeof value === 'string' && value.startsWith('data:image/jpeg')) {
              notifyImage(value);
            }
          } catch (e) {}
          return originalSrcDescriptor.set.call(this, value);
        },
        get() {
          return originalSrcDescriptor.get.call(this);
        },
        configurable: true,
        enumerable: true
      });
    }
  } catch (e) {
    console.warn('[ImageStitcher] Failed to hook Image.prototype.src', e);
  }

  // 2. setAttribute のフック
  try {
    const originalSetAttribute = Element.prototype.setAttribute;
    Element.prototype.setAttribute = function (name, value) {
      try {
        if (typeof value === 'string' && value.startsWith('data:image/jpeg')) {
          notifyImage(value);
        }
      } catch (e) {}
      return originalSetAttribute.apply(this, arguments);
    };
  } catch (e) {}

  // 3. Canvas drawImage のフック (Canvasに描画された画像の検出)
  try {
    if (window.CanvasRenderingContext2D) {
      const originalDrawImage = CanvasRenderingContext2D.prototype.drawImage;
      CanvasRenderingContext2D.prototype.drawImage = function (image, ...args) {
        try {
          if (image) {
            const src = image.currentSrc || image.src;
            if (src && typeof src === 'string' && src.startsWith('data:image/jpeg')) {
              notifyImage(src);
            }
          }
        } catch (e) {}
        return originalDrawImage.apply(this, [image, ...args]);
      };
    }
  } catch (e) {}

  // 4. Fetch インターセプト
  if (window.fetch) {
    const originalFetch = window.fetch;
    window.fetch = async function (...args) {
      const response = await originalFetch.apply(this, args);
      try {
        const clone = response.clone();
        clone.text().then(text => {
          const uris = extractDataUris(text);
          if (uris.length > 0) notifyImages(uris);
        }).catch(() => {});
      } catch (e) {}
      return response;
    };
  }

  // 5. XMLHttpRequest インターセプト
  if (window.XMLHttpRequest) {
    const originalSend = XMLHttpRequest.prototype.send;
    XMLHttpRequest.prototype.send = function (...args) {
      this.addEventListener('load', function () {
        try {
          if (this.responseType === '' || this.responseType === 'text') {
            const uris = extractDataUris(this.responseText);
            if (uris.length > 0) notifyImages(uris);
          }
        } catch (e) {}
      });
      return originalSend.apply(this, args);
    };
  }

  // 6. 既存のDOM内に既に存在するimg要素を走査
  function scanExisting() {
    try {
      const imgs = document.querySelectorAll('img');
      imgs.forEach(img => {
        const src = img.currentSrc || img.src;
        if (src && src.startsWith('data:image/jpeg')) {
          notifyImage(src);
        }
      });
    } catch (e) {}
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', scanExisting);
  } else {
    scanExisting();
  }
})();
