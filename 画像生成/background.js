// background.js - タブごとの画像一元管理 & バッジ更新 & ダウンロード

// tabId -> { images: [{ id, dataUri, addedAt }], set: Set<string> }
const tabStore = new Map();

function getStore(tabId) {
  if (!tabStore.has(tabId)) {
    tabStore.set(tabId, {
      images: [],
      set: new Set()
    });
  }
  return tabStore.get(tabId);
}

// 重複除外用キー
function getImageKey(dataUri) {
  if (!dataUri || dataUri.length <= 128) return dataUri;
  return `${dataUri.length}:${dataUri.slice(0, 80)}:${dataUri.slice(-80)}`;
}

// バッジ更新
function updateBadge(tabId) {
  const store = getStore(tabId);
  const count = store.images.length;
  if (count > 0) {
    chrome.action.setBadgeText({ text: String(count), tabId: tabId });
    chrome.action.setBadgeBackgroundColor({ color: '#2563EB', tabId: tabId });
  } else {
    chrome.action.setBadgeText({ text: '', tabId: tabId });
  }
}

// タブが閉じられたらメモリ解放
chrome.tabs.onRemoved.addListener((tabId) => {
  tabStore.delete(tabId);
});

// タブが更新（リロードやURL変更）されたらクリア
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === 'loading') {
    tabStore.delete(tabId);
    updateBadge(tabId);
  }
});

// メッセージハンドラ
chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const tabId = message.tabId || (sender.tab ? sender.tab.id : null);

  if (message.action === 'addImage' && tabId) {
    const store = getStore(tabId);
    const dataUri = message.dataUri;
    const key = getImageKey(dataUri);

    if (!store.set.has(key)) {
      store.set.add(key);
      store.images.push({
        id: Date.now() + '_' + Math.random().toString(36).substr(2, 6),
        dataUri: dataUri,
        addedAt: new Date().toISOString()
      });
      updateBadge(tabId);
    }
    sendResponse({ count: store.images.length });
    return false;
  }

  if (message.action === 'addImages' && tabId && Array.isArray(message.images)) {
    const store = getStore(tabId);
    let added = 0;
    message.images.forEach(uri => {
      const key = getImageKey(uri);
      if (!store.set.has(key)) {
        store.set.add(key);
        store.images.push({
          id: Date.now() + '_' + Math.random().toString(36).substr(2, 6),
          dataUri: uri,
          addedAt: new Date().toISOString()
        });
        added++;
      }
    });
    if (added > 0) {
      updateBadge(tabId);
    }
    sendResponse({ count: store.images.length });
    return false;
  }

  if (message.action === 'getImages' && tabId) {
    const store = getStore(tabId);
    sendResponse({ images: store.images, count: store.images.length });
    return false;
  }

  if (message.action === 'clearImages' && tabId) {
    tabStore.delete(tabId);
    updateBadge(tabId);
    sendResponse({ count: 0 });
    return false;
  }

  if (message.action === 'removeImage' && tabId && message.id) {
    const store = getStore(tabId);
    const idx = store.images.findIndex(item => item.id === message.id);
    if (idx !== -1) {
      store.images.splice(idx, 1);
      updateBadge(tabId);
    }
    sendResponse({ images: store.images });
    return false;
  }

  if (message.action === 'downloadImage') {
    chrome.downloads.download({
      url: message.dataUrl,
      filename: message.filename || 'stitched_image.png',
      saveAs: true
    }, (downloadId) => {
      sendResponse({ downloadId: downloadId, success: !!downloadId });
    });
    return true;
  }
});
