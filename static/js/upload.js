/* ── upload.js — Drag-and-drop upload with multi-file queue ── */

window._uploadFiles = [];

function initDropZone() {
  const zone = $('drop-zone');
  const fileInput = $('file-input');

  zone.addEventListener('click', () => fileInput.click());
  zone.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') fileInput.click(); });

  ['dragenter', 'dragover'].forEach(evt => {
    zone.addEventListener(evt, e => { e.preventDefault(); zone.classList.add('drag-over'); });
  });
  ['dragleave', 'dragend', 'drop'].forEach(evt => {
    zone.addEventListener(evt, e => { e.preventDefault(); zone.classList.remove('drag-over'); });
  });

  zone.addEventListener('drop', e => {
    e.preventDefault();
    addFilesToQueue(Array.from(e.dataTransfer.files));
  });
  fileInput.addEventListener('change', () => {
    addFilesToQueue(Array.from(fileInput.files));
    fileInput.value = '';
  });
}

function formatBytes(bytes) {
  if (!bytes) return '—';
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  if (bytes < 1024 * 1024 * 1024) return (bytes / 1024 / 1024).toFixed(1) + ' MB';
  return (bytes / 1024 / 1024 / 1024).toFixed(2) + ' GB';
}

function addFilesToQueue(files) {
  window._uploadFiles = window._uploadFiles.concat(files);
  renderQueue();
}

function renderQueue() {
  const files = window._uploadFiles;
  const queueEl = $('upload-queue');
  const metaEl = $('upload-meta');
  const submitBtn = $('upload-submit-btn');

  if (!files.length) {
    queueEl.classList.add('hidden');
    metaEl.classList.add('hidden');
    submitBtn.disabled = true;
    return;
  }

  queueEl.classList.remove('hidden');
  metaEl.classList.remove('hidden');
  submitBtn.disabled = false;

  queueEl.innerHTML = files.map((f, idx) => `
    <div class="upload-queue-item">
      <div class="upload-queue-info">
        <div class="upload-queue-name" title="${escHtml(f.name)}">${escHtml(f.name)}</div>
        <div class="upload-queue-size">${formatBytes(f.size)}</div>
      </div>
      <button class="upload-queue-remove" data-idx="${idx}" title="Remove" aria-label="Remove ${escHtml(f.name)}">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round">
          <line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>
        </svg>
      </button>
    </div>
  `).join('');

  queueEl.querySelectorAll('.upload-queue-remove').forEach(btn => {
    btn.addEventListener('click', () => {
      const idx = parseInt(btn.dataset.idx);
      window._uploadFiles.splice(idx, 1);
      renderQueue();
    });
  });

  // Auto-fill title from first file name if empty
  const titleInput = $('upload-title');
  if (!titleInput.value && files.length) {
    titleInput.value = files[0].name.replace(/\.[^.]+$/, '').replace(/[-_]/g, ' ');
  }
}

function initUploadForm() {
  $('upload-submit-btn').addEventListener('click', handleUpload);
}

async function handleUpload() {
  const files = window._uploadFiles;
  if (!files.length) return;

  const title = $('upload-title').value.trim();
  if (!title) {
    $('upload-title').focus();
    showToast('Please enter a title.', 'error');
    return;
  }

  const progressWrap = $('upload-progress-wrap');
  const progressFill = $('upload-progress-fill');
  const progressLabel = $('upload-progress-label');
  const progressPct = $('upload-progress-pct');
  const submitBtn = $('upload-submit-btn');
  const errorEl = $('upload-error');

  submitBtn.disabled = true;
  progressWrap.classList.remove('hidden');
  errorEl.classList.add('hidden');
  errorEl.innerHTML = '';

  const errors = [];
  let uploaded = 0;

  for (let i = 0; i < files.length; i++) {
    const file = files[i];
    const pct = Math.round((i / files.length) * 100);
    progressFill.style.width = `${pct}%`;
    progressLabel.textContent = `Uploading ${i + 1} of ${files.length}: ${file.name}`;
    progressPct.textContent = `${pct}%`;

    const formData = new FormData();
    formData.append('file', file);
    formData.append('title', files.length === 1 ? title : `${title} (${i + 1})`);
    formData.append('description', $('upload-description').value.trim());
    formData.append('channel', 'public'); // always public for now
    const catId = $('upload-category')?.value;
    if (catId) formData.append('category_id', catId);
    const tags = $('upload-tags')?.value?.trim();
    if (tags) formData.append('tags', tags);

    try {
      const res = await api.uploadMedia(formData);
      // Handle both old {id,...} and new {success, message, media} shapes
      const mediaData = res?.media || res;
      uploaded++;
      progressFill.style.width = `${Math.round(((i + 1) / files.length) * 100)}%`;
      progressLabel.textContent = `✓ ${file.name} uploaded`;
    } catch (err) {
      const msg = err?.message || String(err);
      errors.push(`${file.name}: ${msg}`);
      console.error('[Upload FAIL]', file.name, msg);
    }
  }

  // Final state
  progressFill.style.width = '100%';
  progressPct.textContent = '100%';

  if (errors.length) {
    errorEl.innerHTML = `<strong>Some uploads failed:</strong><br>` +
      errors.map(e => escHtml(e)).join('<br>');
    errorEl.classList.remove('hidden');
    showToast(
      `${uploaded} succeeded, ${errors.length} failed.`,
      uploaded ? 'default' : 'error'
    );
  } else {
    // All succeeded — show confirmation and close
    progressLabel.textContent = `✓ All ${uploaded} file(s) uploaded to Telegram!`;
    showToast(
      `${uploaded} file${uploaded > 1 ? 's' : ''} uploaded successfully! 🎉`,
      'success'
    );

    // Small delay so user sees the success state before modal closes
    await new Promise(r => setTimeout(r, 900));
    closeUploadModal();

    // Reset form for next use
    window._uploadFiles = [];

    // Refresh feed if on a feed view
    if (typeof renderFeedView === 'function' &&
        ['/', '/latest', '/trending', '/popular'].includes(AppState?.route || '')) {
      renderFeedView('latest');
    }
  }

  submitBtn.disabled = false;
  // Leave progress bar visible (user can close modal)
}
