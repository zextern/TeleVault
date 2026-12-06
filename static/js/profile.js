/* ── profile.js — My profile, user profiles, uploads, bookmarks ── */

async function renderMyProfile() {
  if (!Auth.isLoggedIn()) { navigate('/'); openAuthModal('login'); return; }
  const user = Auth.getUser();
  renderUserProfile(user.username);
}

async function renderMyUploads() {
  if (!Auth.isLoggedIn()) { navigate('/'); openAuthModal('login'); return; }
  const user = Auth.getUser();
  const view = $('app-view');
  view.innerHTML = `
    <div class="feed-header">
      <h1 class="feed-title">My Uploads</h1>
      <button class="btn btn-primary" onclick="openUploadModal()">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
        Upload
      </button>
    </div>
    <div id="uploads-grid" class="feed-grid"></div>
    <div class="load-more-wrap hidden" id="uploads-loader"><div class="spinner"></div></div>
    <div class="empty-state hidden" id="uploads-empty">
      <h3>No uploads yet</h3>
      <button class="btn btn-primary" onclick="openUploadModal()">Upload your first file</button>
    </div>
  `;

  try {
    $('uploads-loader').classList.remove('hidden');
    const res = await api.getUserMedia(user.username, 1);
    $('uploads-loader').classList.add('hidden');
    const items = res?.items || [];
    if (!items.length) { $('uploads-empty').classList.remove('hidden'); return; }
    const grid = $('uploads-grid');
    const frag = document.createDocumentFragment();
    items.forEach(item => {
      const div = document.createElement('div');
      div.innerHTML = mediaCardHtml(item);
      const card = div.firstElementChild;
      // Add edit/delete button
      const editBtn = document.createElement('button');
      editBtn.className = 'btn btn-ghost btn-sm';
      editBtn.style = 'position:absolute;top:8px;left:8px;z-index:2;background:rgba(0,0,0,.5)';
      editBtn.innerHTML = '✕';
      editBtn.title = 'Delete';
      editBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        if (!confirm('Delete this item?')) return;
        try {
          await api.deleteMedia(item.id);
          card.remove();
          showToast('Deleted.', 'default');
        } catch (err) { showToast(err.message, 'error'); }
      });
      card.style.position = 'relative';
      card.appendChild(editBtn);
      frag.appendChild(card);
    });
    grid.appendChild(frag);
    observeReveal(grid.querySelectorAll('.feed-card'));
  } catch (err) {
    showToast(err.message, 'error');
  }
}

async function renderMyBookmarks() {
  if (!Auth.isLoggedIn()) { navigate('/'); openAuthModal('login'); return; }
  const view = $('app-view');
  view.innerHTML = `
    <div class="feed-header"><h1 class="feed-title">Saved Items</h1></div>
    <div id="bookmarks-grid" class="feed-grid"></div>
    <div class="load-more-wrap hidden" id="bookmarks-loader"><div class="spinner"></div></div>
    <div class="empty-state hidden" id="bookmarks-empty"><h3>Nothing saved yet.</h3><p class="text-muted">Click the bookmark icon on any item.</p></div>
  `;
  try {
    $('bookmarks-loader').classList.remove('hidden');
    const res = await api.myBookmarks(1);
    $('bookmarks-loader').classList.add('hidden');
    const items = res?.items || [];
    if (!items.length) { $('bookmarks-empty').classList.remove('hidden'); return; }
    const grid = $('bookmarks-grid');
    const frag = document.createDocumentFragment();
    items.forEach(item => {
      const div = document.createElement('div');
      div.innerHTML = mediaCardHtml(item);
      frag.appendChild(div.firstElementChild);
    });
    grid.appendChild(frag);
    observeReveal(grid.querySelectorAll('.feed-card'));
  } catch (err) { showToast(err.message, 'error'); }
}

async function renderUserProfile(username) {
  const view = $('app-view');
  view.innerHTML = `<div class="load-more-wrap"><div class="spinner"></div></div>`;
  try {
    const profile = await api.getProfile(username);
    const isMe = Auth.getUser()?.username === username;

    view.innerHTML = `
      <div class="profile-hero">
        <div class="profile-hero-inner">
          ${avatarEl(profile, 'xl')}
          <div class="profile-info">
            <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:8px">
              <h1 class="profile-username">@${escHtml(profile.username)}</h1>
              <span class="profile-tier-badge tier-${profile.tier}">
                ${profile.tier === 'paid' ? '✦ ' : ''}${profile.tier}
              </span>
            </div>
            ${profile.bio ? `<p class="profile-bio">${escHtml(profile.bio)}</p>` : ''}
            <div class="profile-stats">
              <div class="profile-stat">
                <span class="profile-stat-value">${profile.upload_count ?? 0}</span>
                <span class="profile-stat-label">Uploads</span>
              </div>
              <div class="profile-stat">
                <span class="profile-stat-value">${profile.follower_count ?? 0}</span>
                <span class="profile-stat-label">Followers</span>
              </div>
              <div class="profile-stat">
                <span class="profile-stat-value">${profile.following_count ?? 0}</span>
                <span class="profile-stat-label">Following</span>
              </div>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-shrink:0">
            ${isMe
              ? `<button class="btn btn-ghost" onclick="openUploadModal()">Upload</button>`
              : Auth.isLoggedIn()
                ? `<button id="follow-btn" class="btn ${profile.user_follows ? 'btn-ghost' : 'btn-primary'}">${profile.user_follows ? 'Unfollow' : 'Follow'}</button>`
                : ''
            }
          </div>
        </div>
      </div>

      <div id="profile-grid" class="feed-grid"></div>
      <div class="load-more-wrap hidden" id="profile-loader"><div class="spinner"></div></div>
      <div class="empty-state hidden" id="profile-empty">
        <h3>No uploads yet.</h3>
      </div>
    `;

    // Follow button
    const followBtn = $('follow-btn');
    if (followBtn) {
      let follows = profile.user_follows;
      followBtn.addEventListener('click', async () => {
        try {
          if (follows) {
            await api.unfollowUser(username);
            follows = false;
            followBtn.textContent = 'Follow';
            followBtn.classList.add('btn-primary');
            followBtn.classList.remove('btn-ghost');
          } else {
            await api.followUser(username);
            follows = true;
            followBtn.textContent = 'Unfollow';
            followBtn.classList.remove('btn-primary');
            followBtn.classList.add('btn-ghost');
          }
        } catch (err) { showToast(err.message, 'error'); }
      });
    }

    // Load media
    $('profile-loader').classList.remove('hidden');
    const res = await api.getUserMedia(username, 1);
    $('profile-loader').classList.add('hidden');
    const items = res?.items || [];
    if (!items.length) { $('profile-empty').classList.remove('hidden'); return; }
    const grid = $('profile-grid');
    const frag = document.createDocumentFragment();
    items.forEach(item => {
      const div = document.createElement('div');
      div.innerHTML = mediaCardHtml(item);
      frag.appendChild(div.firstElementChild);
    });
    grid.appendChild(frag);
    observeReveal(grid.querySelectorAll('.feed-card'));
  } catch (err) {
    view.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}
