// popup.js - 結合ロジック、UI操作、ダウンロード処理

document.addEventListener('DOMContentLoaded', () => {
  const imageCountBadge = document.getElementById('imageCountBadge');
  const btnRescan = document.getElementById('btnRescan');
  const btnClear = document.getElementById('btnClear');
  const btnEmptyRescan = document.getElementById('btnEmptyRescan');
  const emptyState = document.getElementById('emptyState');
  const stitchArea = document.getElementById('stitchArea');
  const overlapSlider = document.getElementById('overlapSlider');
  const overlapInput = document.getElementById('overlapInput');
  const chkShowGuides = document.getElementById('chkShowGuides');
  const canvasDimensions = document.getElementById('canvasDimensions');
  const btnDownload = document.getElementById('btnDownload');
  const stitchCanvas = document.getElementById('stitchCanvas');
  const canvasWrapper = document.getElementById('canvasWrapper');
  const pieceCountText = document.getElementById('pieceCountText');
  const pieceList = document.getElementById('pieceList');
  const statusMessage = document.getElementById('statusMessage');
  const btnZoomIn = document.getElementById('btnZoomIn');
  const btnZoomOut = document.getElementById('btnZoomOut');
  const btnZoomReset = document.getElementById('btnZoomReset');
  const zoomLevelText = document.getElementById('zoomLevelText');

  // 内部状態
  let loadedImageObjects = []; // [{ id, dataUri, img, width, height }]
  let currentOverlap = 5; // 初期値 5px
  let zoomScale = 1.0;
  let isFitMode = true;
  let activeTabId = null;

  function setStatus(text, isError = false) {
    statusMessage.textContent = text;
    statusMessage.style.color = isError ? '#ef4444' : '#64748b';
  }

  async function getActiveTab() {
    const tabs = await chrome.tabs.query({ active: true, currentWindow: true });
    return tabs && tabs[0] ? tabs[0] : null;
  }

  function loadImage(item) {
    return new Promise((resolve) => {
      const img = new Image();
      img.onload = () => {
        resolve({
          id: item.id,
          dataUri: item.dataUri,
          img: img,
          width: img.naturalWidth || img.width,
          height: img.naturalHeight || img.height
        });
      };
      img.onerror = () => {
        console.warn('Failed to load image item', item.id);
        resolve(null);
      };
      img.src = item.dataUri;
    });
  }

  // background.js から収集済み画像リストを取得
  async function fetchImages() {
    setStatus('収集済み画像を読み込み中...');
    try {
      const tab = await getActiveTab();
      if (!tab || !tab.id) {
        showEmpty('アクティブなタブが見つかりません');
        return;
      }
      activeTabId = tab.id;

      // ページ内にまだcontent.jsが動いていない可能性を考慮してDOMスキャンをトリガー
      try {
        await chrome.tabs.sendMessage(activeTabId, { action: 'triggerDomScan' });
      } catch (e) {
        // 未注入タブなら手動注入を試みる
        try {
          await chrome.scripting.executeScript({
            target: { tabId: activeTabId, allFrames: true },
            files: ['content.js']
          });
        } catch (err) {}
      }

      chrome.runtime.sendMessage({ action: 'getImages', tabId: activeTabId }, async (response) => {
        if (!response || !Array.isArray(response.images) || response.images.length === 0) {
          loadedImageObjects = [];
          updateUI();
          setStatus('画像はまだ検出されていません（ページをF5更新すると読み込み時に自動収集されます）');
          return;
        }

        setStatus(`${response.images.length} 枚の画像を処理中...`);
        const promises = response.images.map(item => loadImage(item));
        const results = await Promise.all(promises);
        loadedImageObjects = results.filter(item => item !== null);

        updateUI();
        renderStitchedImage();
        setStatus(`${loadedImageObjects.length} 枚の画像を結合プレビュー中`);
      });
    } catch (e) {
      showEmpty('エラー: ' + e.message);
    }
  }

  function updateUI() {
    const count = loadedImageObjects.length;
    imageCountBadge.textContent = `${count}枚`;
    pieceCountText.textContent = count;

    if (count === 0) {
      emptyState.classList.remove('hidden');
      stitchArea.classList.add('hidden');
    } else {
      emptyState.classList.add('hidden');
      stitchArea.classList.remove('hidden');
      renderPieceList();
    }
  }

  function showEmpty(msg) {
    emptyState.classList.remove('hidden');
    stitchArea.classList.add('hidden');
    imageCountBadge.textContent = '0枚';
    setStatus(msg || '画像がありません');
  }

  // 縦結合レンダリング
  function renderStitchedImage(includeGuides = null) {
    if (loadedImageObjects.length === 0) return;

    const showGuides = includeGuides !== null ? includeGuides : chkShowGuides.checked;
    const overlap = currentOverlap;

    let totalWidth = 0;
    let totalHeight = 0;

    loadedImageObjects.forEach((item, index) => {
      if (item.width > totalWidth) {
        totalWidth = item.width;
      }
      if (index === 0) {
        totalHeight += item.height;
      } else {
        totalHeight += (item.height - overlap);
      }
    });

    if (totalHeight <= 0) totalHeight = 10;
    if (totalWidth <= 0) totalWidth = 10;

    stitchCanvas.width = totalWidth;
    stitchCanvas.height = totalHeight;
    canvasDimensions.textContent = `${totalWidth} × ${totalHeight} px`;

    const ctx = stitchCanvas.getContext('2d');
    ctx.clearRect(0, 0, totalWidth, totalHeight);

    let currentY = 0;
    const seamPositions = [];

    loadedImageObjects.forEach((item, index) => {
      const x = Math.round((totalWidth - item.width) / 2);
      ctx.drawImage(item.img, x, currentY, item.width, item.height);

      if (index > 0) {
        seamPositions.push(currentY);
      }

      currentY += (item.height - overlap);
    });

    if (showGuides) {
      ctx.save();
      ctx.strokeStyle = '#ef4444';
      ctx.lineWidth = Math.max(1, Math.round(totalWidth / 600));
      ctx.setLineDash([6, 6]);

      seamPositions.forEach(y => {
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(totalWidth, y);
        ctx.stroke();
      });
      ctx.restore();
    }

    applyZoom();
  }

  function applyZoom() {
    if (isFitMode) {
      stitchCanvas.style.width = '100%';
      stitchCanvas.style.height = 'auto';
      zoomLevelText.textContent = 'フィット';
      canvasWrapper.style.transform = 'none';
    } else {
      stitchCanvas.style.width = `${stitchCanvas.width}px`;
      stitchCanvas.style.height = `${stitchCanvas.height}px`;
      canvasWrapper.style.transform = `scale(${zoomScale})`;
      zoomLevelText.textContent = `${Math.round(zoomScale * 100)}%`;
    }
  }

  function renderPieceList() {
    pieceList.innerHTML = '';
    loadedImageObjects.forEach((item, index) => {
      const el = document.createElement('div');
      el.className = 'piece-item';
      el.innerHTML = `
        <span class="piece-index">#${index + 1}</span>
        <img class="piece-thumb" src="${item.dataUri}" alt="Piece ${index + 1}">
        <div class="piece-info">
          <span class="piece-dim">${item.width} × ${item.height} px</span>
          <span class="piece-size">${Math.round(item.dataUri.length * 0.75 / 1024)} KB</span>
        </div>
        <div class="piece-actions">
          <button class="btn-mini btn-up" data-idx="${index}" title="上へ移動" ${index === 0 ? 'disabled' : ''}>▲</button>
          <button class="btn-mini btn-down" data-idx="${index}" title="下へ移動" ${index === loadedImageObjects.length - 1 ? 'disabled' : ''}>▼</button>
          <button class="btn-mini btn-mini-danger btn-del" data-idx="${index}" title="このピースを除外">✕</button>
        </div>
      `;
      pieceList.appendChild(el);
    });

    pieceList.querySelectorAll('.btn-up').forEach(btn => {
      btn.addEventListener('click', (e) => {
        const idx = parseInt(e.currentTarget.getAttribute('data-idx'), 10);
        if (idx > 0) {
          const temp = loadedImageObjects[idx];
          loadedImageObjects[idx] = loadedImageObjects[idx - 1];
          loadedImageObjects[idx - 1] = temp;
          renderPieceList();
          renderStitchedImage();
        }
      });
    });

    pieceList.querySelectorAll('.btn-down').forEach(btn => {
      btn.addEventListener('click', (e) => {
        const idx = parseInt(e.currentTarget.getAttribute('data-idx'), 10);
        if (idx < loadedImageObjects.length - 1) {
          const temp = loadedImageObjects[idx];
          loadedImageObjects[idx] = loadedImageObjects[idx + 1];
          loadedImageObjects[idx + 1] = temp;
          renderPieceList();
          renderStitchedImage();
        }
      });
    });

    pieceList.querySelectorAll('.btn-del').forEach(btn => {
      btn.addEventListener('click', (e) => {
        const idx = parseInt(e.currentTarget.getAttribute('data-idx'), 10);
        const removed = loadedImageObjects.splice(idx, 1)[0];
        if (activeTabId && removed) {
          chrome.runtime.sendMessage({ action: 'removeImage', tabId: activeTabId, id: removed.id });
        }
        updateUI();
        renderStitchedImage();
      });
    });
  }

  function setOverlap(val) {
    const num = parseInt(val, 10) || 0;
    currentOverlap = num;
    overlapSlider.value = num;
    overlapInput.value = num;
    renderStitchedImage();
  }

  overlapSlider.addEventListener('input', (e) => {
    setOverlap(e.target.value);
  });

  overlapInput.addEventListener('change', (e) => {
    setOverlap(e.target.value);
  });

  document.querySelectorAll('.btn-preset').forEach(btn => {
    btn.addEventListener('click', () => {
      const val = btn.getAttribute('data-val');
      setOverlap(val);
    });
  });

  chkShowGuides.addEventListener('change', () => {
    renderStitchedImage();
  });

  btnZoomIn.addEventListener('click', () => {
    isFitMode = false;
    zoomScale = Math.min(zoomScale + 0.25, 3.0);
    applyZoom();
  });

  btnZoomOut.addEventListener('click', () => {
    isFitMode = false;
    zoomScale = Math.max(zoomScale - 0.25, 0.25);
    applyZoom();
  });

  btnZoomReset.addEventListener('click', () => {
    isFitMode = true;
    zoomScale = 1.0;
    applyZoom();
  });

  btnDownload.addEventListener('click', () => {
    if (loadedImageObjects.length === 0) return;

    setStatus('PNG画像を生成中...');
    renderStitchedImage(false);

    stitchCanvas.toBlob((blob) => {
      if (!blob) {
        setStatus('画像の書き出しに失敗しました', true);
        return;
      }

      const timestamp = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
      const filename = `stitched_${timestamp}.png`;
      const url = URL.createObjectURL(blob);

      if (chrome.downloads && chrome.downloads.download) {
        chrome.downloads.download({
          url: url,
          filename: filename,
          saveAs: true
        }, (downloadId) => {
          if (chrome.runtime.lastError) {
            fallbackDownload(url, filename);
          } else {
            setStatus(`保存しました: ${filename}`);
          }
        });
      } else {
        fallbackDownload(url, filename);
      }
    }, 'image/png');
  });

  function fallbackDownload(url, filename) {
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setStatus(`保存しました: ${filename}`);
  }

  const triggerRescan = async () => {
    if (!activeTabId) {
      fetchImages();
      return;
    }
    setStatus('再スキャン中...');
    try {
      await chrome.tabs.sendMessage(activeTabId, { action: 'triggerDomScan' });
    } catch (e) {}
    setTimeout(fetchImages, 300);
  };

  btnRescan.addEventListener('click', triggerRescan);
  btnEmptyRescan.addEventListener('click', triggerRescan);

  btnClear.addEventListener('click', () => {
    if (!confirm('収集した画像データをクリアしますか？')) return;
    loadedImageObjects = [];
    if (activeTabId) {
      chrome.runtime.sendMessage({ action: 'clearImages', tabId: activeTabId }, () => {
        updateUI();
        setStatus('クリアしました');
      });
    } else {
      updateUI();
    }
  });

  // 初期ロード
  fetchImages();
});
