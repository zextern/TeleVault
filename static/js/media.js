/* ── media.js — Lightbox, detail view, likes, bookmarks, comments ── */

let _currentMediaId = null;

function initLightbox() {
  const overlay = $('lightbox');
  if (!overlay) return;
  $('lightbox-close')?.addEventListener('click', closeLightbox);
  overlay.addEventListener('click', e => {
    if (e.target === overlay) closeLightbox();
  });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape' && !overlay.classList.contains('hidden')) closeLightbox();
  });
}

function closeLightbox() {
  $('lightbox').classList.add('hidden');
  document.body.style.overflow = '';
  // Stop any video
  const video = $('lightbox-video');
  video.pause();
  video.src = '';
  _currentMediaId = null;
}

async function openMediaLightbox(mediaId) {
  _currentMediaId = mediaId;
  $('lightbox').classList.remove('hidden');
  document.body.style.overflow = 'hidden';

  // Reset panel
  $('lightbox-panel').innerHTML = `<div class="load-more-wrap"><div class="spinner"></div></div>`;
  $('lightbox-img').classList.add('hidden');
  $('lightbox-video').classList.add('hidden');
  $('lightbox-doc-placeholder').classList.add('hidden');

  try {
    const media = await api.getMedia(mediaId);
    await renderLightboxContent(media);
  } catch (err) {
    $('lightbox-panel').innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function renderLightboxContent(media) {
  const isImage = media.file_type === 'image' || media.file_type === 'gif';
  const isVideo = media.file_type === 'video';

  if (isImage) {
    const img = $('lightbox-img');
    // Use thumbnail if available, otherwise stream the full image
    img.src = media.thumbnail || `/api/media/${media.id}/thumb`;
    img.alt = media.title;
    img.classList.remove('hidden');
  } else if (isVideo) {
    const video = $('lightbox-video');
    video.src = `/api/media/${media.id}/stream`;
    video.classList.remove('hidden');
  } else {
    const doc = $('lightbox-doc-placeholder');
    $('lightbox-doc-name').textContent = media.title;
    doc.classList.remove('hidden');
  }

  // Build panel
  const liked     = media.user_liked     || false;
  const bookmarked= media.user_bookmarked || false;

  $('lightbox-panel').innerHTML = `
    <div>
      <h2 class="lightbox-panel-title">${escHtml(media.title)}</h2>
      ${media.description ? `<p style="color:var(--text-300);font-size:13px;margin-top:8px;line-height:1.6">${escHtml(media.description)}</p>` : ''}
    </div>

    <div class="lightbox-actions">
      <button id="lb-like-btn" class="action-btn ${liked ? 'liked' : ''}" title="Like">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="${liked ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2"><path d="M20.84 4.61a5.5 5.5 0 0 0-7.78 0L12 5.67l-1.06-1.06a5.5 5.5 0 0 0-7.78 7.78l1.06 1.06L12 21.23l7.78-7.78 1.06-1.06a5.5 5.5 0 0 0 0-7.78z"/></svg>
        <span id="lb-like-count">${formatNumber(media.like_count)}</span>
      </button>
      <button id="lb-bookmark-btn" class="action-btn ${bookmarked ? 'bookmarked' : ''}" title="Bookmark">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="${bookmarked ? 'currentColor' : 'none'}" stroke="currentColor" stroke-width="2"><path d="m19 21-7-5-7 5V5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2z"/></svg>
        Bookmark
      </button>
      <a href="${media.telegram_file_id ? `/api/media/${media.id}/download` : '#'}"
         class="action-btn" target="_blank" rel="noopener" title="Download">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15" transform="rotate(180 12 9)"/></svg>
        Download
      </a>
    </div>

    <div class="lightbox-panel-meta">
      <div class="meta-row"><span>Type</span><span class="badge badge-neutral">${media.file_type}</span></div>
      <div class="meta-row"><span>Views</span><span>${formatNumber(media.view_count)}</span></div>
      ${media.file_size ? `<div class="meta-row"><span>Size</span><span>${formatBytes(media.file_size)}</span></div>` : ''}
      <div class="meta-row"><span>Uploaded</span><span>${timeAgo(media.created_at)}</span></div>
      ${media.owner ? `<div class="meta-row"><span>By</span>
        <a href="/u/${escHtml(media.owner.username)}" data-route="/u/${escHtml(media.owner.username)}" class="link">${escHtml(media.owner.username)}</a>
      </div>` : ''}
      ${media.channel_type === 'public'
        ? '<div class="meta-row"><span>Storage</span><span class="badge badge-neutral">Public</span></div>'
        : '<div class="meta-row"><span>Storage</span><span class="badge badge-warning">Private ✦</span></div>'}
    </div>

    ${media.tags?.length ? `
    <div>
      <div class="sidebar-section-label" style="padding:0 0 8px">Tags</div>
      <div class="tag-cloud" style="padding:0">
        ${media.tags.map(t => `<a href="/tag/${escHtml(t.slug)}" class="tag-pill" data-route="/tag/${escHtml(t.slug)}">#${escHtml(t.name)}</a>`).join('')}
      </div>
    </div>
    ` : ''}

    <div class="lightbox-comments-section">
      <div class="sidebar-section-label" style="padding:0 0 8px">Comments</div>
      <div id="lb-comments"></div>
      ${Auth.isLoggedIn() ? `
        <div class="comment-input-wrap">
          <textarea id="lb-comment-input" class="comment-input" placeholder="Add a comment…" rows="1"></textarea>
          <button id="lb-comment-submit" class="btn btn-primary btn-sm">Post</button>
        </div>
      ` : `<p class="text-muted" style="font-size:12px"><button class="link" onclick="openAuthModal('login')">Sign in</button> to comment.</p>`}
    </div>

    ${Auth.isLoggedIn() ? `
      <button id="lb-report-btn" class="btn btn-ghost btn-sm" style="align-self:flex-start;color:var(--red-500)">Report</button>
    ` : ''}
  `;

  // Wire up actions
  const likeBtn = $('lb-like-btn');
  const bookmarkBtn = $('lb-bookmark-btn');
  let isLiked = liked;
  let isBookmarked = bookmarked;
  let likeCount = media.like_count;

  likeBtn?.addEventListener('click', async () => {
    if (!Auth.isLoggedIn()) { openAuthModal('login'); return; }
    try {
      if (isLiked) {
        await api.unlikeMedia(media.id);
        isLiked = false;
        likeCount--;
        likeBtn.classList.remove('liked');
        likeBtn.querySelector('svg').setAttribute('fill', 'none');
      } else {
        await api.likeMedia(media.id);
        isLiked = true;
        likeCount++;
        likeBtn.classList.add('liked');
        likeBtn.querySelector('svg').setAttribute('fill', 'currentColor');
      }
      $('lb-like-count').textContent = formatNumber(likeCount);
    } catch (err) { showToast(err.message, 'error'); }
  });

  bookmarkBtn?.addEventListener('click', async () => {
    if (!Auth.isLoggedIn()) { openAuthModal('login'); return; }
    try {
      if (isBookmarked) {
        await api.unbookmarkMedia(media.id);
        isBookmarked = false;
        bookmarkBtn.classList.remove('bookmarked');
        bookmarkBtn.querySelector('svg').setAttribute('fill', 'none');
        showToast('Removed from bookmarks.', 'default');
      } else {
        await api.bookmarkMedia(media.id);
        isBookmarked = true;
        bookmarkBtn.classList.add('bookmarked');
        bookmarkBtn.querySelector('svg').setAttribute('fill', 'currentColor');
        showToast('Saved to bookmarks!', 'success');
      }
    } catch (err) { showToast(err.message, 'error'); }
  });

  // Load comments
  loadComments(media.id);

  $('lb-comment-submit')?.addEventListener('click', () => postComment(media.id));
  $('lb-comment-input')?.addEventListener('keydown', e => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      postComment(media.id);
    }
  });

  $('lb-report-btn')?.addEventListener('click', () => {
    const reason = prompt('Reason for report:');
    if (reason) {
      api.reportMedia(media.id, { reason })
        .then(() => showToast('Report submitted.', 'success'))
        .catch(err => showToast(err.message, 'error'));
    }
  });
}

async function loadComments(mediaId) {
  const el = $('lb-comments');
  if (!el) return;
  try {
    const res = await api.getComments(mediaId, 1);
    const items = res?.items || [];
    if (!items.length) {
      el.innerHTML = `<p class="text-muted" style="font-size:12px">No comments yet.</p>`;
      return;
    }
    el.innerHTML = items.map(c => `
      <div class="comment-item">
        <div class="comment-body">
          <div class="comment-author">${escHtml(c.username || c.owner?.username || 'User')}</div>
          <div class="comment-content">${escHtml(c.content)}</div>
          <div class="comment-time">${timeAgo(c.created_at)}</div>
        </div>
      </div>
    `).join('');
  } catch { el.innerHTML = ''; }
}

async function postComment(mediaId) {
  const input = $('lb-comment-input');
  const content = input?.value?.trim();
  if (!content) return;
  try {
    await api.addComment(mediaId, { content });
    input.value = '';
    loadComments(mediaId);
  } catch (err) { showToast(err.message, 'error'); }
}

// formatBytes is defined in upload.js (loaded first) — do not duplicate here
